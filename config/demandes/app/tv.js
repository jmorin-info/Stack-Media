/* Page « Mes demandes » : « Lire sur la TV », mini-télécommande, aide « Premiers pas » et « Quoi de neuf »
   (19/12/2026, chantier registre-20261219 ; module serveur tv.py). Chargé après options.js ; réutilise $, esc, j, msg, profil.
   Rien ne part vers la box sans un appui explicite ; une lecture en cours n'est jamais remplacée sans confirmation. */
"use strict";
(function(){
const css=`
.tv-bt{width:100%;margin:6px 0 2px}.tv-lire{background:transparent;border:1px solid var(--accent);color:var(--accent);font-weight:600}.tv-lire:hover:not(:disabled){background:#D4A54A1a}
.ep .bt button.tvb{min-width:44px}
#tv-pastille{position:fixed;right:14px;bottom:calc(76px + env(safe-area-inset-bottom));z-index:30;border-radius:999px;min-height:48px;padding:0 16px;
  background:var(--card);border:1px solid var(--line);color:var(--txt);box-shadow:0 6px 18px #0006;font-weight:650;display:flex;align-items:center;gap:8px}
#tv-pastille.lit{border-color:var(--accent)}
#tv-pastille .pt{width:8px;height:8px;border-radius:50%;background:var(--dim)}#tv-pastille.lit .pt{background:var(--ok)}
dialog#tv,dialog#aide{max-width:520px;width:calc(100% - 24px);border:1px solid var(--line);border-radius:16px;background:var(--card);color:var(--txt);padding:18px}
dialog#tv::backdrop,dialog#aide::backdrop{background:#000a}
#tv h3,#aide h3{margin:0 0 6px;font-size:16px;padding-right:36px}
.tv-etat{color:var(--dim);font-size:14px;margin:0 0 12px;min-height:1.2em}
.tv-titre{font-weight:700;margin:0 0 4px}
.tv-barre{height:6px;border-radius:3px;background:var(--line);overflow:hidden;margin:6px 0 2px}.tv-barre i{display:block;height:100%;background:var(--accent)}
.tv-temps{font-variant-numeric:tabular-nums;color:var(--dim);font-size:12px;display:flex;justify-content:space-between}
.tv-cmd{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin:12px 0}
.tv-cmd button{min-height:52px;font-size:16px}
.tv-pistes{display:grid;gap:8px}.tv-pistes label{display:grid;gap:4px;font-size:14px;color:var(--dim)}
.tv-pistes select{min-height:44px;width:100%}
.aide-onglets{display:flex;gap:6px;margin:4px 0 12px}.aide-onglets button{flex:1;min-height:40px;border-radius:999px}
.aide-onglets button[aria-pressed="true"]{background:var(--txt);color:var(--bg)}
.pas{counter-reset:p;list-style:none;padding:0;margin:0;display:grid;gap:10px}
.pas li{counter-increment:p;display:grid;grid-template-columns:32px 1fr;gap:10px;align-items:start}
.pas li::before{content:counter(p);width:28px;height:28px;border-radius:50%;background:var(--accent);color:#fff;display:grid;place-items:center;font-weight:800}
.pas b{display:block}.pas span{color:var(--dim);font-size:14px}
.nv{border-top:1px solid var(--line);padding:10px 0}.nv:first-child{border-top:0}
.nv h4{margin:0 0 2px;font-size:16px}.nv time{color:var(--dim);font-size:12px}.nv p{margin:4px 0 0;font-size:14px}
.nv .ou{color:var(--dim);font-size:12px}
#aide-bandeau{display:flex;gap:10px;align-items:center;justify-content:space-between;background:var(--card2);border:1px solid var(--accent);border-radius:12px;padding:8px 12px;margin:10px 0 0;font-size:14px}
#aide-bandeau button{min-height:44px;min-width:44px}
`;
const st=document.createElement("style");st.textContent=css;document.head.appendChild(st);
const stock={get(k){try{return localStorage.getItem(k)}catch(e){return null}},set(k,v){try{localStorage.setItem(k,v)}catch(e){}}};
const hm=s=>{s=Math.max(0,s|0);const h=s/3600|0,m=(s%3600)/60|0,x=s%60;return(h?h+":"+String(m).padStart(2,"0"):m)+":"+String(x).padStart(2,"0")};

async function tvPost(corps){
  try{const r=await fetch("/w/tv",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify(corps)});
    if(r.status===401){location.reload();return {ok:false}}return await r.json()}
  catch(e){return {ok:false,message:"Service injoignable"}}
}
async function lireTV(o,s,e,b){
  if(b)b.disabled=true;
  const corps={action:"lire",type:o.type,tmdb:o.tmdb,profil,titre:o.titre||o.title||"",annee:o.annee||o.year||""};
  if(o.type==="tv"){corps.s=s;corps.e=e}
  if(o.type==="movie"&&o.version)corps.version=o.version;   /* pwa-suite-20261224 (lot E) : version gardée à côté */
  let d=await tvPost(corps);
  if(d.confirmer){if(await confirmerPage(d.message)){corps.confirmer=1;d=await tvPost(corps)}else{if(b)b.disabled=false;return}}
  msg(d.message||(d.ok?"Lancé sur la télé.":"Pas lancé."));
  if(b)b.disabled=false;
  if(d.ok){setTimeout(()=>{(window.ouvrirRC||ouvrirTV)()},1200)}
}
window.lireTV=lireTV;

/* ---------- boutons dans la fiche ---------- */
let FO=null;
const prev=window.apresFiche;
window.apresFiche=o=>{FO=o;if(prev)prev(o)};
function decorerFiche(){
  const el=document.getElementById("f-options");if(!el||!FO||!FO.tmdb)return;
  if(FO.type==="movie"){
    if(el.querySelector(".tv-bt"))return;
    const ok=el.querySelector('[data-o="regarder"]')||/Dans ta médiathèque/.test(el.textContent);
    if(!ok)return;
    const b=document.createElement("button");b.type="button";b.className="tv-bt tv-lire";b.innerHTML=ic("tv")+" Lire sur la TV";
    b.title="Lance le film sur la TV du salon, là où tu t'étais arrêté";b.onclick=()=>lireTV(FO,null,null,b);
    const ch=el.querySelector(".choix");
    if(ch&&/Dans ta médiathèque/.test(ch.textContent))ch.insertAdjacentElement("beforebegin",b);   // lot 6 (22/12) : titre chez toi = la télé d'abord, visible sans défiler
    else (ch||el).insertAdjacentElement(ch?"afterend":"afterbegin",b);
  }else{
    const sp=el.querySelector('.saisons [aria-pressed="true"]');const s=sp?+sp.dataset.saison:null;if(s==null)return;
    el.querySelectorAll(".ep").forEach(r=>{
      const bt=r.querySelector(".bt");if(!bt||bt.querySelector(".tvb"))return;
      const dispo=r.querySelector(".ok")||r.querySelector('[data-o="regarder-ep"]');if(!dispo)return;
      const e=+r.dataset.ep,b=document.createElement("button");b.type="button";b.className="tvb";b.innerHTML=ic("tv");
      b.title="Lire l'épisode "+e+" sur la TV";b.setAttribute("aria-label","Lire l'épisode "+e+" sur la TV");b.onclick=()=>lireTV(FO,s,e,b);
      bt.insertBefore(b,bt.firstChild);
    });
  }
}
const fc=document.getElementById("f-corps");
if(fc)new MutationObserver(()=>{clearTimeout(decorerFiche.t);decorerFiche.t=setTimeout(decorerFiche,120)}).observe(fc,{childList:true,subtree:true});

/* ---------- mini-télécommande ---------- */
document.body.insertAdjacentHTML("beforeend",`<button type="button" id="tv-pastille" aria-haspopup="dialog" aria-label="Télécommande de la télé"><span class="pt"></span>${ic("tv","g")} <span class="tv-txt">TV</span></button>
<dialog id="tv" aria-labelledby="tv-h"><button type="button" class="fermer" data-fermer aria-label="Fermer">${ic("x","g")}</button><h3 id="tv-h">Télé du salon</h3><div id="tv-corps"><p class="tv-etat">Connexion à la box…</p></div></dialog>
<dialog id="aide" aria-labelledby="aide-h"><button type="button" class="fermer" data-fermer aria-label="Fermer">${ic("x","g")}</button><h3 id="aide-h">Aide</h3>
<div class="aide-onglets" role="group"><button type="button" data-ao="pas" aria-pressed="true">Premiers pas</button><button type="button" data-ao="neuf" aria-pressed="false">Quoi de neuf</button></div><div id="aide-corps"></div></dialog>`);
const D=document.getElementById("tv"),C=document.getElementById("tv-corps"),pastille=document.getElementById("tv-pastille");
{const nv=document.querySelector("nav.vues");if(nv)nv.appendChild(pastille)}   // lot 7 : bouton TV rangé dans la barre de navigation (il ne flotte plus au-dessus des cartes)
let tvT=null,ETAT=null;
function rendreTV(d){
  ETAT=d;pastille.classList.toggle("lit",!!(d&&d.lecture));
  absence(d);
  if(d&&d.absente){C.innerHTML=`<p class="tv-etat">${esc(d.message)}</p>${boutonReveil(d)}`;return}
  const levee=d&&typeof d.pause_levee==="number"?`<p class="detail">Pause d'absence levée à ${new Date(d.pause_levee*1000).toLocaleTimeString("fr-FR",{hour:"2-digit",minute:"2-digit"})}.</p><button type="button" data-box-pause style="min-height:44px">Remettre en pause</button>`:"";
  if(!d||!d.joignable){C.innerHTML=`<p class="tv-etat">${esc((d&&d.message)||"La box ne répond pas.")}</p>${levee}`;return}
  const L=d.lecture;
  if(!L){C.innerHTML=`<p class="tv-etat">Rien en lecture sur la télé${d.profil_kodi?` (profil de la box : ${esc(d.profil_kodi)})`:""}.</p><p class="detail">Ouvre une fiche et appuie sur « Lire sur la TV ».</p>${levee}`;return}
  const pc=L.duree?Math.min(100,L.position*100/L.duree):0;
  const opt=(arr,cur,off)=>(off?`<option value="off" ${cur==null?"selected":""}>Désactivés</option>`:"")+arr.map(a=>`<option value="${a.index}" ${a.index===cur?"selected":""}>${esc(a.nom)}</option>`).join("");
  C.innerHTML=`<p class="tv-titre">${esc(L.titre||"Lecture en cours")}</p>
    <div class="tv-barre"><i style="width:${pc}%"></i></div><div class="tv-temps"><span>${hm(L.position)}</span><span>${L.pause?"En pause":""}</span><span>${L.duree?hm(L.duree):""}</span></div>
    <div class="tv-cmd"><button type="button" data-tv="reculer" aria-label="Reculer de 30 secondes">−30 s</button>
      <button type="button" data-tv="${L.pause?"reprendre":"pause"}" class="prim" aria-label="${L.pause?"Reprendre":"Pause"}">${L.pause?ic("play","g"):ic("pause","g")}</button>
      <button type="button" data-tv="avancer" aria-label="Avancer de 30 secondes">+30 s</button>
      <button type="button" data-tv="stop" aria-label="Arrêter la lecture">${ic("square","g")}</button></div>
    <div class="tv-pistes">${L.audio.length>1?`<label>Langue (piste audio)<select data-tvs="audio">${opt(L.audio,L.audio_actuel)}</select></label>`:""}
      ${L.soustitres.length?`<label>Sous-titres<select data-tvs="soustitres">${opt(L.soustitres,L.st_actuel,true)}</select></label>`:""}</div>`;
}
async function majTV(){
  try{rendreTV(await j("/w/tv/etat"))}catch(e){rendreTV({joignable:false,message:"Service injoignable"})}
  clearTimeout(tvT);if(D.open)tvT=setTimeout(majTV,ETAT&&ETAT.lecture?4000:10000);
}
function ouvrirTV(){if(!D.open)D.showModal();majTV()}
pastille.onclick=()=>(window.ouvrirRC||ouvrirTV)();
D.addEventListener("close",()=>clearTimeout(tvT));
D.addEventListener("click",async ev=>{
  if(ev.target===D||ev.target.closest("[data-fermer]")){D.close();return}
  const b=ev.target.closest("[data-tv]");if(!b)return;
  if(b.dataset.tv==="stop"&&!await confirmerPage("Arrêter la lecture sur la télé ?"))return;
  b.disabled=true;const d=await tvPost({action:b.dataset.tv});b.disabled=false;
  if(!d.ok)msg(d.message||"Commande refusée");if(d.etat)rendreTV(d.etat);else majTV();
});
D.addEventListener("change",async ev=>{
  const s=ev.target.closest("[data-tvs]");if(!s)return;
  const d=await tvPost({action:s.dataset.tvs,index:s.value});if(!d.ok)msg(d.message||"Commande refusée");if(d.etat)rendreTV(d.etat);
});
/* pwa-suite-20261224 : « pause d'absence » de la box (témoin du socle). La page le dit une fois (carte « À ton retour » de l'accueil, panneau TV),
   les boutons « Lire sur la TV » sont grisés et disent pourquoi au toucher ; « Je suis rentré : réveiller la box » dépose une demande que la
   station exécute (POST /w/box/reveil). Tout le reste de la page est inchangé ; la notification du téléphone part toujours. */
let ABS=null;
function boutonReveil(d){
  const h=d&&d.reveil_demande?new Date(d.reveil_demande*1000).toLocaleTimeString("fr-FR",{hour:"2-digit",minute:"2-digit"}):"";
  return h?`<p class="detail">Pause levée à ${h} : le lecteur de salon reprend ses tâches dans les prochaines minutes.</p><button type="button" data-box-annuler style="min-height:44px">Annuler : laisser en pause</button>`
    :`<button type="button" class="prim" data-box-reveil style="min-height:44px">${ic("house","g")} Je suis rentré : réveiller la box</button>`;
}
function absence(d){
  const a=!!(d&&d.absente);ABS=a?d:null;document.body.classList.toggle("box-absente",a);
  let c=document.getElementById("box-retour");
  if(!a){if(c)c.remove();return}
  if(!c){c=document.createElement("section");c.id="box-retour";c.className="opt";c.setAttribute("aria-label","À ton retour");
    const ac=document.getElementById("vue-accueil");
    (ac||document.querySelector("main")||document.body).prepend(c)}
  /* pwa-suite-20261224 (vitrine) : par défaut une simple pastille ; la carte complète seulement après une tentative vers la box */
  c.classList.toggle("box-pastille",!TENTE);
  c.innerHTML=TENTE?`<h4>${ic("house","l")} À ton retour</h4><p class="n">${esc(d.message)}</p>${boutonReveil(d)}`
    :`<span>${ic("house")} Box en pause pendant ton absence</span>${d.reveil_demande?`<small>Pause levée à ${new Date(d.reveil_demande*1000).toLocaleTimeString("fr-FR",{hour:"2-digit",minute:"2-digit"})}</small><button type="button" data-box-annuler>Annuler</button>`:`<button type="button" data-box-reveil>Réveiller</button>`}`;
}
let TENTE=false;
document.addEventListener("click",async ev=>{
  const r=ev.target.closest("[data-box-reveil]");
  const pa=ev.target.closest("[data-box-pause]");
  if(pa){if(!window.confirmerFeuille||!await window.confirmerFeuille("Remettre en pause ?","Le lecteur de salon arrête ses tâches et la lecture sur la TV jusqu'à ton retour.","Remettre en pause"))return;
    pa.disabled=true;const d=await fetch("/w/box/reveil",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify({pause:true})})
      .then(x=>x.json()).catch(()=>({ok:false,message:"La médiathèque ne répond pas. Elle redémarre peut-être."}));
    msg((d&&d.message)||"");if(!(d&&d.ok))pa.disabled=false;return}
  const an=ev.target.closest("[data-box-annuler]");
  if(an){an.disabled=true;const d=await fetch("/w/box/reveil",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify({annuler:true})})
      .then(x=>x.json()).catch(()=>({ok:false,message:"La médiathèque ne répond pas. Elle redémarre peut-être."}));
    msg((d&&d.message)||"");an.disabled=false;if(d&&d.ok&&ABS){ABS.reveil_demande=null;absence(ABS);if(D.open)rendreTV(ABS)}return}
  if(r){r.disabled=true;
    /* garde du 26/12 : deux temps. Le premier envoi ne lève rien : il rend un jeton ; la feuille « Tu es rentré ? » demande l'accord ; le second envoi confirme. */
    const env=c=>fetch("/w/box/reveil",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify(c)})
      .then(x=>x.json()).catch(()=>({ok:false,message:"La médiathèque ne répond pas. Elle redémarre peut-être."}));
    let d=await env({});
    if(d&&d.confirmer===true&&typeof d.jeton==="string"){
      const t0=Date.now(),oui=window.confirmerFeuille?await window.confirmerFeuille(d.titre||"Tu es rentré ?",d.message||"",d.bouton||"Oui, lever la pause"):false;
      if(!oui){r.disabled=false;return}
      if(Date.now()-t0<1100)await new Promise(z=>setTimeout(z,1100-(Date.now()-t0)));
      d=await env({confirme:true,jeton:d.jeton})}
    msg((d&&d.message)||"C'est noté.");r.disabled=false;if(ABS){ABS.reveil_demande=d.reveil_demande||ABS.reveil_demande;absence(ABS);if(D.open)rendreTV(ABS)}return}
  if(!ABS)return;
  const b=ev.target.closest('.tv-bt, #d-une-tv, #d-principal .d-pr-bt, [data-tv-ep], [data-a="tvb"]');
  if(b&&(b.matches(".tv-bt, #d-une-tv, [data-tv-ep], [data-a=tvb]")||/sur la TV/i.test(b.textContent))){ev.preventDefault();ev.stopImmediatePropagation();msg("Box en pause pendant ton absence : la lecture sur la box reprendra à ton retour.");if(!TENTE){TENTE=true;absence(ABS)}}
},true);
document.head.insertAdjacentHTML("beforeend",`<style>body.box-absente .tv-bt,body.box-absente #d-une-tv,body.box-absente #d-principal .d-pr-bt:has(use[href="#i-tv"]){opacity:.45}#box-retour{margin:12px 16px}
#box-retour.box-pastille{display:flex;align-items:center;justify-content:space-between;gap:8px;min-height:44px;padding:4px 6px 4px 14px;border-radius:999px;background:var(--s1);border:1px solid var(--s3);font-size:14px;color:var(--t2)}
#box-retour.box-pastille span{display:flex;align-items:center;gap:8px}#box-retour.box-pastille small{padding:0 10px;color:var(--t3)}
#box-retour.box-pastille button{min-height:36px;padding:0 14px;border-radius:999px;border:1px solid var(--s3);background:var(--s2);color:var(--t1);font:inherit;font-size:14px}</style>`);
/* état discret de la pastille (box qui lit), toutes les 60 s seulement quand la page est visible */
async function sonde(){if(document.visibilityState==="visible"&&!D.open){try{const d=await j("/w/tv/etat");pastille.classList.toggle("lit",!!(d&&d.lecture));absence(d)}catch(e){}}setTimeout(sonde,60000)}
setTimeout(sonde,1500);

/* ---------- aide : premiers pas et quoi de neuf ---------- */
const PAS=[
  ["Chercher","Touche la loupe et tape un titre (les fautes sont tolérées). Ouvre la fiche : tu vois tout de suite si c'est chez toi, en streaming ou à demander."],
  ["Demander ou regarder","Dans la fiche, le bouton doré fait l'essentiel : « Demander » ajoute le titre à la médiathèque, « Lire sur la TV » le lance sur la télé. « Télécharger » enregistre sur ce téléphone."],
  ["Lire sur la télé","« Lire sur la TV » lance le film ou l'épisode sur la télé du salon. Le bouton TV de la barre d'onglets sert de télécommande : pause, ±30 s, langue, sous-titres."],
  ["Me prévenir","Pas encore sorti ? « Me prévenir » : le titre est demandé tout seul à sa sortie et une notification arrive sur le téléphone."],
  ["Ma liste et Bilan","« + Ma liste » garde une idée sans rien demander. Plus › Bilan montre ce que tu regardes et propose (sans jamais rien faire seul) de libérer la place."]
];
const AC=document.getElementById("aide-corps"),A=document.getElementById("aide");
function aidePas(){AC.innerHTML=`<ol class="pas">${PAS.map(p=>`<li><div><b>${esc(p[0])}</b><span>${esc(p[1])}</span></div></li>`).join("")}</ol>
  <p class="detail">Profil Enfants : dessins animés et films familiaux seulement ; rien ne se supprime depuis ce profil.</p>`}
async function aideNeuf(){
  AC.innerHTML=`<p class="tv-etat">Chargement…</p>`;
  let d;try{d=await j("/w/nouveautes")}catch(e){d={entrees:[]}}
  const es=d.entrees||[];
  AC.innerHTML=es.length?es.map(x=>`<div class="nv"><time>${esc(x.date_fr||x.date||"")}</time><h4>${esc(x.titre||"")}</h4><p>${esc(x.texte||"")}</p>${x.ou?`<div class="ou">Où : ${esc(x.ou)}</div>`:""}</div>`).join(""):`<p class="tv-etat">Rien de neuf pour l'instant.</p>`;
  if(es[0])stock.set("nouveautes-vues",es[0].id||es[0].date||"");
  const bd=document.getElementById("aide-bandeau");if(bd)bd.remove();
}
function ouvrirAide(onglet){A.querySelectorAll("[data-ao]").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.ao===onglet)));(onglet==="neuf"?aideNeuf:aidePas)();if(!A.open)A.showModal()}
window.ouvrirAide=ouvrirAide;
A.addEventListener("click",ev=>{if(ev.target===A||ev.target.closest("[data-fermer]")){A.close();return}const b=ev.target.closest("[data-ao]");if(b)window.ouvrirAide(b.dataset.ao)});   /* pwa-design-20261223b : une seule aide (« Comment faire… » de design.js) */
const haut=document.querySelector("header .haut");
if(haut){const a=document.createElement("button");a.type="button";a.className="lien";a.id="b-aide";a.innerHTML=ic("circle-help");a.title="Aide et nouveautés";a.setAttribute("aria-label","Aide : premiers pas et quoi de neuf");a.onclick=()=>window.ouvrirAide("pas");haut.appendChild(a)}
/* V1-06 : bandeau discret quand le quota horaire d'un indexeur est atteint (vérifié au chargement puis toutes les 5 min, page visible) */
async function quota(){
  if(document.visibilityState==="visible"){try{const d=await j("/w/quota");let b=document.getElementById("quota-bandeau");
    if(d&&d.message){if(!b){const m=document.querySelector("main");if(m){m.insertAdjacentHTML("afterbegin",'<div id="quota-bandeau" role="status" style="background:var(--card2);border:1px solid var(--line);border-radius:12px;padding:8px 12px;margin:10px 0 0;font-size:14px;color:var(--dim)"></div>');b=document.getElementById("quota-bandeau")}}if(b)b.innerHTML=ic("hourglass","l")+" "+esc(d.message)}
    else if(b)b.remove()}catch(e){}}
  setTimeout(quota,300000);
}
setTimeout(quota,1500);
/* bandeau « Nouveautés » une seule fois par nouvelle entrée ; « Premiers pas » ouvert d'office à la toute première visite */
(async()=>{
  /* lot « erreurs et mots » (V1) : rien ne s'ouvre sans geste. Au premier passage, l'aide est PROPOSÉE par une ligne, et seulement
     quand la page a ses données (jamais par-dessus « Pas de connexion à la maison »). */
  const premier=!stock.get("aide-vue");
  let d;try{d=await j("/w/nouveautes")}catch(e){return}
  if(premier){
    const m=document.querySelector("main");if(!m||document.body.classList.contains("sans-donnees"))return;
    m.insertAdjacentHTML("afterbegin",`<div id="aide-bandeau" role="status"><span>Première fois ici ? Deux minutes pour voir comment faire.</span><span><button type="button" id="bd-voir">Voir</button> <button type="button" id="bd-ok" aria-label="Masquer">${ic("x")}</button></span></div>`);
    const fin=()=>{stock.set("aide-vue","1");const b=document.getElementById("aide-bandeau");if(b)b.remove()};
    document.getElementById("bd-voir").onclick=()=>{fin();ouvrirAide("pas")};
    document.getElementById("bd-ok").onclick=fin;
    return}
  const x=(d.entrees||[])[0];if(!x||stock.get("nouveautes-vues")===(x.id||x.date||""))return;
  const m=document.querySelector("main");if(!m)return;
  m.insertAdjacentHTML("afterbegin",`<div id="aide-bandeau" role="status"><span>Nouveau : ${esc(x.titre||"")}</span><span><button type="button" id="bd-voir">Voir</button> <button type="button" id="bd-ok" aria-label="Masquer">${ic("x")}</button></span></div>`);
  document.getElementById("bd-voir").onclick=()=>ouvrirAide("neuf");
  document.getElementById("bd-ok").onclick=()=>{stock.set("nouveautes-vues",x.id||x.date||"");document.getElementById("aide-bandeau").remove()};
})();
})();
