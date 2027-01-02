/* Page « Mes demandes » : Télécommande complète + « Demander à la TV » (pwa-20261222 ; module serveur telecommande.py).
   Écran plein (feuille) ouvert par la pastille TV : bandeau « en cours de lecture », pavé tactile, retour/accueil/menu/infos, transport, volume,
   pistes audio et sous-titres, saisie de texte vers le clavier de la télé, raccourcis, champ « Demander à la TV » (clavier iOS ou reconnaissance vocale web).
   Rien ne part vers la box sans un geste de l'utilisateur ; une lecture en cours n'est jamais remplacée sans confirmation. Réutilise $, esc, j, msg, profil. */
"use strict";
(function(){
const css=`
#rc{width:100vw;max-width:520px;height:100dvh;max-height:100dvh;margin:0 auto;border:0;border-radius:0;padding:0;background:#000;color:var(--txt)}
@media(min-width:560px){#rc{height:min(94dvh,920px);margin:3dvh auto;border:1px solid var(--line);border-radius:22px}}
#rc::backdrop{background:#000e}
#rc .rc-in{display:flex;flex-direction:column;gap:14px;padding:max(14px,env(safe-area-inset-top)) max(16px,env(safe-area-inset-right)) calc(20px + env(safe-area-inset-bottom)) max(16px,env(safe-area-inset-left));overflow-y:auto;height:100%;-webkit-overflow-scrolling:touch}
/* état de la box sous le titre : à côté, le bouton fermer sortait de l'écran d'un téléphone */
#rc .rc-haut{display:grid;grid-template-columns:minmax(0,1fr);grid-auto-columns:auto;align-items:center;gap:0 10px;min-height:44px}
#rc .rc-haut h2{margin:0;font-weight:300;font-size:1.25rem;letter-spacing:.03em;grid-area:1/1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
@media(max-width:350px){#rc .rc-haut #rc-h{font-size:20px!important}}
#rc .rc-lien{grid-area:2/1;min-width:0;display:inline-flex;align-items:center;gap:6px;font-size:12px;color:var(--dim)}
#rc .rc-lien i{width:8px;height:8px;border-radius:50%;background:var(--dim);display:inline-block}
#rc .rc-lien.on i{background:var(--ok)}#rc .rc-lien.off i{background:var(--bad)}
#rc .fermer{position:static;grid-row:1/3}
#rc button{min-height:48px;touch-action:manipulation;user-select:none;-webkit-user-select:none}
#rc button:active:not(:disabled){transform:scale(.96);background:#D4A54A22}
/* bandeau en cours de lecture */
.rc-lec{display:flex;gap:12px;align-items:center;background:var(--card);border:1px solid var(--line);border-radius:16px;padding:10px}
.rc-lec img,.rc-lec .rc-aff{width:56px;height:84px;border-radius:8px;object-fit:cover;background:var(--card2);flex:none}
.rc-lec .c{flex:1;min-width:0}
.rc-lec .t{font-weight:600;line-height:1.2;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.rc-lec .s{color:var(--dim);font-size:14px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.rc-barre{height:5px;border-radius:3px;background:#222;margin:8px 0 2px;overflow:hidden}.rc-barre i{display:block;height:100%;background:linear-gradient(90deg,#a9832f,var(--accent));transition:width .6s}
/* barre de position : le doigt a 44 px de haut, la barre garde ses 5 px */
.rc-pos{position:relative;height:44px;margin:-12px 0 -16px}.rc-pos .rc-barre{position:absolute;left:0;right:0;top:20px;margin:0}
.rc-pos input{position:absolute;inset:0;width:100%;height:100%;margin:0;padding:0;border:0;background:none;-webkit-appearance:none;appearance:none;cursor:pointer;touch-action:pan-y}
.rc-pos input::-webkit-slider-runnable-track{height:44px;background:none}.rc-pos input::-moz-range-track{height:44px;background:none}
.rc-pos input::-webkit-slider-thumb{-webkit-appearance:none;width:18px;height:18px;margin-top:13px;border:0;border-radius:50%;background:var(--accent);box-shadow:0 1px 4px #000a}
.rc-pos input::-moz-range-thumb{width:18px;height:18px;border:0;border-radius:50%;background:var(--accent)}
.rc-pos input:focus-visible{outline:2px solid var(--accent);outline-offset:-10px;border-radius:12px}
.rc-pistes button>span{min-width:0;overflow-wrap:anywhere}.rc-pistes button small{display:block;color:var(--dim);font-size:12px;font-weight:400}
.rc-temps{display:flex;justify-content:space-between;color:var(--dim);font-size:12px;font-variant-numeric:tabular-nums}
.rc-qual{display:flex;flex-wrap:wrap;gap:4px;margin-top:6px}
.rc-rien{color:var(--dim);background:var(--card);border:1px dashed #33333a;border-radius:16px;padding:14px;text-align:center;font-weight:300}
/* demander à la TV */
.rc-ia{display:grid;grid-template-columns:1fr 48px;gap:8px}
.rc-ia input{min-height:48px;border-radius:14px;border:1px solid var(--line);background:var(--card);color:var(--txt);padding:0 14px;font:inherit;font-size:1rem}
.rc-ia input:focus{outline:none;border-color:var(--accent);box-shadow:0 0 0 3px #D4A54A33}
.rc-ia button{padding:0;border-radius:14px}
#rc-ia-aide{color:var(--dim);font-size:12px;margin:-6px 2px 0;min-height:1.1em}
#rc-rep{background:var(--card);border:1px solid #6b5521;border-left:3px solid var(--accent);border-radius:14px;padding:10px 12px;font-size:16px;line-height:1.35}
#rc-rep[hidden]{display:none}
#rc-rep .cands{display:grid;gap:8px;margin-top:8px}
#rc-rep .cand{display:flex;gap:10px;align-items:center;text-align:left;padding:6px 10px}
#rc-rep .cand img{width:36px;height:54px;border-radius:6px;object-fit:cover;background:var(--card2)}
#rc-rep .sug{display:flex;gap:8px;overflow-x:auto;margin-top:8px;padding-bottom:4px}
#rc-rep .sug button{flex:none;width:110px;padding:0;overflow:hidden;text-align:left;min-height:0}
#rc-rep .sug img{width:100%;aspect-ratio:2/3;object-fit:cover;display:block}
#rc-rep .sug span{display:block;font-size:12px;padding:4px 6px;line-height:1.2}
/* pavé */
.rc-pad-z{display:flex;justify-content:center;padding:4px 0}
#rc-pad{position:relative;width:min(72vw,264px);aspect-ratio:1;border-radius:50%;background:radial-gradient(circle at 50% 40%,#17171a,#0b0b0d 70%);border:1px solid #2a2a30;touch-action:none;box-shadow:0 10px 30px #000c,inset 0 1px 0 #ffffff10}
#rc-pad .fl{position:absolute;color:var(--accent);opacity:.85;pointer-events:none;line-height:1}#rc-pad .fl .ic{width:28px;height:28px;vertical-align:top}
#rc-pad .h{top:9%;left:50%;transform:translateX(-50%)}#rc-pad .b{bottom:9%;left:50%;transform:translateX(-50%)}#rc-pad .g{left:9%;top:50%;transform:translateY(-50%)}#rc-pad .d{right:9%;top:50%;transform:translateY(-50%)}
#rc-ok{position:absolute;left:50%;top:50%;width:36%;aspect-ratio:1;transform:translate(-50%,-50%);border-radius:50%;background:#111114;border:1px solid #D4A54A88;display:grid;place-items:center;font-weight:600;letter-spacing:.06em;color:var(--accent);pointer-events:none}
#rc-pad.act #rc-ok{background:#D4A54A33}
#rc-pad .astuce{position:absolute;bottom:-22px;left:0;right:0;text-align:center;color:var(--dim);font-size:12px}
.rc-rang{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin-top:16px}
.rc-rang button{padding:4px 2px;font-size:14px;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:2px}
.rc-rang svg{width:22px;height:22px}
.rc-lect{display:grid;grid-template-columns:repeat(5,1fr);gap:8px}
.rc-lect button{padding:0;font-size:14px;font-weight:600}
.rc-lect .gros{background:var(--accent);color:var(--accent-txt);border-color:var(--accent);font-size:20px}
.rc-lect2{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.rc-lect2 button[hidden]{display:none}
.rc-vol{display:grid;grid-template-columns:1fr 1fr 1fr;gap:8px;align-items:stretch}
.rc-vol .niv{display:grid;place-items:center;border:1px solid var(--line);border-radius:12px;background:var(--card);font-variant-numeric:tabular-nums;color:var(--dim);font-size:14px}
#rc h3{margin:6px 0 0;font-size:12px;font-weight:600;letter-spacing:.1em;text-transform:uppercase;color:var(--accent)}
.rc-pistes{display:grid;gap:6px}
.rc-pistes button{display:flex;align-items:center;gap:10px;text-align:left;justify-content:flex-start;padding:8px 12px;min-height:48px}
.rc-pistes button::before{content:"";width:14px;height:14px;border-radius:50%;border:2px solid #555;flex:none}
.rc-pistes button[aria-checked="true"]{border-color:var(--accent);background:#D4A54A14}
.rc-pistes button[aria-checked="true"]::before{border-color:var(--accent);background:radial-gradient(circle,var(--accent) 45%,transparent 50%)}
.rc-texte{display:grid;grid-template-columns:1fr auto;gap:8px}
.rc-texte input{min-height:48px;border-radius:12px;border:1px solid var(--line);background:var(--card);color:var(--txt);padding:0 12px;font:inherit}
.rc-chips{display:flex;gap:8px;flex-wrap:wrap}
.rc-chips button{border-radius:999px;padding:0 16px}
.rc-liste{display:flex;gap:8px;overflow-x:auto;padding-bottom:4px;scrollbar-width:none}
.rc-liste button{flex:none;width:96px;padding:0;overflow:hidden;text-align:left;min-height:0}
.rc-liste img{width:100%;aspect-ratio:2/3;object-fit:cover;display:block}
.rc-liste span{display:block;font-size:12px;padding:4px 6px;line-height:1.2;min-height:2.6em}
`;
const st=document.createElement("style");st.textContent=css;document.head.appendChild(st);
const vib=n=>{try{navigator.vibrate&&navigator.vibrate(n)}catch(e){}};
const hm=s=>{s=Math.max(0,s|0);const h=s/3600|0,m=(s%3600)/60|0,x=s%60;return(h?h+":"+String(m).padStart(2,"0"):m)+":"+String(x).padStart(2,"0")};
const ico=p=>`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${p}</svg>`;
const KIDS=()=>profil==="enfants";

document.body.insertAdjacentHTML("beforeend",`<dialog id="rc" aria-labelledby="rc-h"><div class="rc-in">
 <div class="rc-haut"><h2 id="rc-h">Télécommande</h2><span class="rc-lien" id="rc-lien" role="status"><i></i><span>connexion…</span></span><button type="button" class="fermer" data-rc-fermer aria-label="Fermer la télécommande">${ic("x","g")}</button></div>
 <div id="rc-lec"></div>
 <form class="rc-ia" id="rc-form" autocomplete="off"><input id="rc-q" type="text" enterkeyhint="send" autocapitalize="off" autocorrect="off" maxlength="200" placeholder="Demander à la TV : « lance Dune »" aria-label="Demander à la TV"><button type="button" id="rc-mic" aria-label="Dicter la demande">${ico('<rect x="9" y="3" width="6" height="12" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>')}</button></form>
 <p id="rc-ia-aide" aria-live="polite"></p>
 <div id="rc-rep" role="status" aria-live="polite" hidden></div>
 <div class="rc-pad-z"><div id="rc-pad" role="group" aria-label="Pavé directionnel : touche ou glisse pour naviguer"><span class="fl h">${ic("chevron-up","g")}</span><span class="fl b">${ic("chevron-down","g")}</span><span class="fl g">${ic("chevron-left","g")}</span><span class="fl d">${ic("chevron-right","g")}</span><div id="rc-ok">OK</div></div></div>
 <div class="rc-rang">
  <button type="button" data-c="retour" aria-label="Retour">${ico('<path d="M9 14 4 9l5-5"/><path d="M4 9h10a6 6 0 0 1 0 12h-3"/>')}Retour</button>
  <button type="button" data-c="accueil" aria-label="Accueil de la télé">${ico('<path d="M3 10.5 12 3l9 7.5V21h-6v-6H9v6H3z"/>')}Accueil</button>
  <button type="button" data-c="menu" aria-label="Menu contextuel">${ico('<circle cx="5" cy="12" r="1.2"/><circle cx="12" cy="12" r="1.2"/><circle cx="19" cy="12" r="1.2"/>')}Menu</button>
  <button type="button" data-c="infos" aria-label="Informations">${ico('<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5v.01"/>')}Infos</button></div>
 <h3>Lecture</h3>
 <div class="rc-lect"><button type="button" data-c="reculer" data-n="30" aria-label="Reculer de 30 secondes">−30</button><button type="button" data-c="reculer" data-n="10" aria-label="Reculer de 10 secondes">−10</button>
  <button type="button" class="gros" id="rc-pp" data-c="bascule" aria-label="Lecture ou pause">${ic("play","g")}</button><button type="button" data-c="avancer" data-n="10" aria-label="Avancer de 10 secondes">+10</button><button type="button" data-c="avancer" data-n="30" aria-label="Avancer de 30 secondes">+30</button></div>
 <div class="rc-lect2"><button type="button" id="rc-intro" data-c="passer_intro" hidden>${ic("skip-forward")} Passer l'intro</button><button type="button" id="rc-suiv" data-c="suivant" hidden>${ic("skip-forward")} Épisode suivant</button><button type="button" data-c="stop" aria-label="Arrêter la lecture">${ic("square")} Stop</button></div>
 <h3>Volume</h3>
 <div class="rc-vol"><button type="button" data-c="volume_moins" aria-label="Volume moins">${ic("volume-1")} Vol −</button><button type="button" data-c="muet" id="rc-muet" aria-label="Muet">Muet<span class="niv" id="rc-niv" style="display:none"></span></button><button type="button" data-c="volume_plus" aria-label="Volume plus">${ic("volume-2")} Vol +</button></div>
 <div id="rc-pistes"></div>
 <h3>Saisie de texte</h3>
 <form class="rc-texte" id="rc-texte" autocomplete="off"><input id="rc-t" type="text" maxlength="80" placeholder="Texte pour la recherche sur la télé" aria-label="Texte à envoyer au clavier de la télé" autocapitalize="off"><button type="submit">Envoyer</button></form>
 <h3>Raccourcis</h3>
 <div class="rc-chips" id="rc-chips"></div><div id="rc-listes"></div>
</div></dialog>`);

const D=document.getElementById("rc"),Q=document.getElementById("rc-q"),REPN=document.getElementById("rc-rep"),AIDE=document.getElementById("rc-ia-aide");
let T=null,E=null,sig="",GLISSE=false;
async function post(u,corps){
  try{const r=await fetch(u,{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify(Object.assign({profil},corps))});
    if(r.status===401){location.reload();return {ok:false}}return await r.json()}
  catch(e){return {ok:false,message:"Service injoignable : réessaie dans un instant."}}
}
/* file d'attente : une touche à la fois, jamais plus de 4 en attente (la box ne supporte pas les rafales) */
let file=Promise.resolve(),attente=0;
function touche(c,extra){
  if(attente>=4)return file;attente++;vib(12);
  file=file.then(async()=>{const d=await post("/w/tv/rc",Object.assign({cmd:c},extra||{}));if(!d.ok&&d.message)msg(d.message,"err");return d}).finally(()=>{attente--;clearTimeout(T);T=setTimeout(maj,350)});
  return file;
}
function rendreLien(d){
  const l=document.getElementById("rc-lien"),ok=d&&d.joignable,cl="rc-lien "+(ok?"on":"off"),tx=ok?"Box : connectée":(d&&d.message?"Box : injoignable":"Hors ligne");
  if(l.className!==cl)l.className=cl;if(l.lastChild.textContent!==tx)l.lastChild.textContent=tx;   // audits-20261227 : la box ici, la TV juste dessous (tvlg.js) : un nom par appareil
}
function pastilles(q){return (q||[]).map(b=>`<span class="bd tech">${esc(b)}</span>`).join("")}
/* rien au repos (29/12) : un bloc n'est réécrit que si son contenu change (leçon du 25/12) ; pendant une lecture, seuls la barre et les temps bougent */
const ECRIT=new WeakMap();
function ecrire(el,h){if(ECRIT.get(el)===h&&(h===""?!el.firstChild:!!el.firstChild))return false;ECRIT.set(el,h);el.innerHTML=h;return true}
const txt=(el,v)=>{if(el&&el.textContent!==v)el.textContent=v};
function rendre(d){
  E=d;rendreLien(d);
  const z=document.getElementById("rc-lec"),L=d&&d.lecture;
  const s=JSON.stringify([d&&d.joignable,L&&[L.titre,L.pause,L.audio_actuel,L.st_actuel,L.intro,L.serie,(L.audio_pistes||[]).map(p=>p.detail||p.libelle),(L.st_pistes||[]).map(p=>p.detail||p.libelle)]]);
  if(!d||!d.joignable){ecrire(z,`<p class="rc-rien">${esc((d&&d.message)||"La box ne répond pas.")}<br><button type="button" data-rc-retry style="margin-top:8px">Réessayer</button></p>`);ecrire(document.getElementById("rc-pistes"),"");sig="";majBoutons(null);return}
  if(!L){ecrire(z,`<p class="rc-rien">Rien en lecture sur la télé${d.profil_kodi?` (profil de la box : ${esc(d.profil_kodi)})`:""}.<br><small>Dis ou tape un titre ci-dessous, ou ouvre une fiche et touche « Lire sur la TV ».</small></p>`);ecrire(document.getElementById("rc-pistes"),"");sig="";majBoutons(d);return}
  const pc=L.duree?Math.min(100,L.position*100/L.duree):0,reste=L.duree?L.duree-L.position:0;
  const fin=L.duree?new Date(Date.now()+reste*1000).toLocaleTimeString("fr-FR",{hour:"2-digit",minute:"2-digit"}):"";
  const img=urlOk(L.affiche)?`<img src="${esc(L.affiche)}" alt="" decoding="async">`:`<span class="rc-aff"></span>`;
  /* la charpente (affiche, titre, pastilles) n'est écrite que si elle change ; la barre et les temps sont mis à jour sur place, valeur par valeur */
  const neuve=ecrire(z,`<div class="rc-lec">${img}<div class="c"><div class="t">${esc(L.titre_court||L.titre||"Lecture en cours")}</div><div class="s">${esc(L.sous_titre||"")}${L.pause?" · en pause":""}</div>
    <div class="rc-pos"><div class="rc-barre" aria-hidden="true"><i></i></div>${L.duree?`<input type="range" id="rc-pos" min="0" max="${+L.duree|0}" step="1" aria-label="Position dans le film">`:""}</div>
    <div class="rc-temps"><span></span><span></span></div><div class="rc-qual">${pastilles(L.qualite)}</div></div></div>`);
  const ba=z.querySelector(".rc-barre"),tp=z.querySelectorAll(".rc-temps span"),la=pc+"%",po=document.getElementById("rc-pos");
  if(neuve)GLISSE=false;   // charpente refaite (autre film, pause) : la barre que tenait le doigt n'existe plus
  if(!GLISSE){   // le doigt est sur la barre : la relecture ne la lui arrache pas
    if(ba){const i=ba.firstElementChild;if(i&&i.style.width!==la)i.style.width=la}
    if(po&&po.value!==String(L.position|0)){po.value=String(L.position|0);po.setAttribute("aria-valuetext",hm(L.position)+" sur "+hm(L.duree))}
    txt(tp[0],hm(L.position))}
  txt(tp[1],L.duree?"reste "+hm(reste)+" · fin "+fin:"");
  if(s!==sig){sig=s;rendrePistes(L)}
  majBoutons(d);
}
const nomPiste=p=>`<span>${esc(p.libelle)}${p.detail?`<small>${esc(p.detail)}</small>`:""}</span>`;
function rendrePistes(L){
  const a=L.audio_pistes||[],t=L.st_pistes||[];
  ecrire(document.getElementById("rc-pistes"),(a.length>1?`<h3>Langue (audio)</h3><div class="rc-pistes" role="radiogroup" aria-label="Piste audio">${a.map(p=>`<button type="button" role="radio" aria-checked="${p.index===L.audio_actuel}" data-pa="${p.index}">${nomPiste(p)}</button>`).join("")}</div>`:"")
   +(t.length?`<h3>Sous-titres</h3><div class="rc-pistes" role="radiogroup" aria-label="Sous-titres"><button type="button" role="radio" aria-checked="${L.st_actuel==null}" data-ps="off">Désactivés</button>${t.map(p=>`<button type="button" role="radio" aria-checked="${p.index===L.st_actuel}" data-ps="${p.index}">${nomPiste(p)}</button>`).join("")}</div>`:""));
}
function majBoutons(d){
  const L=d&&d.lecture,v=d&&d.volume;
  ecrire(document.getElementById("rc-pp"),L&&L.pause?ic("play","g"):ic("pause","g"));
  const bi=document.getElementById("rc-intro"),bs=document.getElementById("rc-suiv");
  if(bi.hidden!==!(L&&L.intro))bi.hidden=!(L&&L.intro);
  if(bs.hidden!==!(L&&L.serie))bs.hidden=!(L&&L.serie);
  const m=document.getElementById("rc-muet"),mu=!!(v&&v.muet),bc=mu?"var(--accent)":"";
  if(m.firstChild.textContent!==(mu?"Son coupé":"Muet"))m.firstChild.textContent=mu?"Son coupé":"Muet";
  if(m.getAttribute("aria-pressed")!==String(mu))m.setAttribute("aria-pressed",String(mu));
  if(m.style.borderColor!==bc)m.style.borderColor=bc;
}
/* rien au repos (29/12) : page masquée, aucune lecture et aucun réarmement ; la relecture reprend au retour (visibilitychange, plus bas) */
async function maj(){
  clearTimeout(T);if(!D.open||document.hidden)return;
  let d;try{d=await j("/w/tv/riche")}catch(e){d={joignable:false,message:"Service injoignable"}}
  if(!D.open||document.hidden)return;
  rendre(d);
  clearTimeout(T);T=setTimeout(maj,E&&E.lecture?3500:8000);
}
document.addEventListener("visibilitychange",()=>{if(document.hidden)clearTimeout(T);else if(D.open)maj()});
/* ---------- pavé tactile : toucher (centre = OK), glisser, maintenir ---------- */
(function(){
  const pad=document.getElementById("rc-pad");let o=null,rep=null,bouge=false;
  const dir=(dx,dy)=>Math.abs(dx)>Math.abs(dy)?(dx>0?"droite":"gauche"):(dy>0?"bas":"haut");
  pad.addEventListener("pointerdown",e=>{
    e.preventDefault();pad.setPointerCapture(e.pointerId);const r=pad.getBoundingClientRect();
    o={x:e.clientX,y:e.clientY,cx:r.left+r.width/2,cy:r.top+r.height/2,R:r.width/2};bouge=false;pad.classList.add("act");
    const dx=e.clientX-o.cx,dy=e.clientY-o.cy,c=Math.hypot(dx,dy)<o.R*.36;
    o.zone=c?"ok":dir(dx,dy);
    rep=setTimeout(()=>{if(!bouge&&o&&o.zone!=="ok"){touche(o.zone);o.repete=setInterval(()=>touche(o.zone),180)}},420);
  });
  pad.addEventListener("pointermove",e=>{
    if(!o)return;const dx=e.clientX-o.x,dy=e.clientY-o.y;
    if(Math.hypot(dx,dy)>34){bouge=true;clearTimeout(rep);clearInterval(o.repete);touche(dir(dx,dy));o.x=e.clientX;o.y=e.clientY}
  });
  const fin=e=>{if(!o)return;clearTimeout(rep);clearInterval(o.repete);if(!bouge&&!o.repete)touche(o.zone);o=null;pad.classList.remove("act")};
  pad.addEventListener("pointerup",fin);pad.addEventListener("pointercancel",()=>{if(o){clearTimeout(rep);clearInterval(o.repete)}o=null;pad.classList.remove("act")});
  pad.addEventListener("keydown",e=>{const m={ArrowUp:"haut",ArrowDown:"bas",ArrowLeft:"gauche",ArrowRight:"droite",Enter:"ok"}[e.key];if(m){e.preventDefault();touche(m)}});
  pad.tabIndex=0;
})();
/* ---------- barre de position (d'après la télécommande de Moonlight, Skolven) : on glisse, l'heure suit le doigt ; le film ne bouge qu'au lâcher ---------- */
D.addEventListener("input",ev=>{
  if(ev.target.id!=="rc-pos")return;GLISSE=true;
  const p=ev.target,v=+p.value,z=document.getElementById("rc-lec"),b=z.querySelector(".rc-barre"),i=b&&b.firstElementChild,t=z.querySelectorAll(".rc-temps span")[0];
  if(i)i.style.width=(+p.max?v*100/+p.max:0)+"%";txt(t,hm(v));p.setAttribute("aria-valuetext",hm(v)+" sur "+hm(+p.max));
});
D.addEventListener("change",async ev=>{
  if(ev.target.id!=="rc-pos")return;
  const p=ev.target;try{await touche("aller",{position:+p.value|0,duree:+p.max|0})}finally{GLISSE=false}
});
/* geste interrompu (appel, retour à l'accueil du téléphone) : la barre reprend la vraie position */
D.addEventListener("pointercancel",ev=>{if(ev.target.id==="rc-pos"){GLISSE=false;maj()}});
D.addEventListener("close",()=>{GLISSE=false});
/* ---------- clics ---------- */
D.addEventListener("click",async ev=>{
  const t=ev.target;
  if(t===D||t.closest("[data-rc-fermer]")){D.close();return}
  if(t.closest("[data-rc-retry]")){maj();return}
  const b=t.closest("[data-c]");
  if(b){
    if(b.dataset.c==="stop"&&!await confirmerPage("Arrêter la lecture sur la télé ?"))return;
    const ex={};if(b.dataset.n)ex.secondes=+b.dataset.n;
    const r=await touche(b.dataset.c,ex);if(r&&r.ok&&b.dataset.c==="passer_intro")msg("Intro passée.");return;
  }
  const pa=t.closest("[data-pa]"),ps=t.closest("[data-ps]");
  if(pa||ps){vib(10);const d=await post("/w/tv/rc",{cmd:pa?"audio":"soustitres",index:pa?pa.dataset.pa:ps.dataset.ps});if(!d.ok)msg(d.message||"Refusé","err");sig="";maj();return}
  const cd=t.closest("[data-choix]");
  if(cd){const o=JSON.parse(cd.dataset.choix);envoyerIA("",o.choix,o.params,o.confirmer);return}
  const sg=t.closest("[data-fiche]");if(sg){const [ty,id]=sg.dataset.fiche.split(":");D.close();location.hash="#fiche/"+ty+"/"+id;return}
  const sc=t.closest("[data-sec]");
  if(sc){
    const s=sc.dataset.sec;
    if(["films","series","seance"].includes(s)){const d=await post("/w/tv/rc",{cmd:"section",section:s});msg(d.ok?(d.message||"Ouvert sur la télé."):(d.message||"Refusé"),d.ok?"":"err");return}
    D.close();if(s==="reprendre"){location.hash="#accueil";setTimeout(()=>{const e=document.getElementById("s-reprendre");e&&e.scrollIntoView({behavior:"smooth"})},300)}else location.hash="#"+s;return;
  }
  const lr=t.closest("[data-lire]");
  if(lr){const o=JSON.parse(lr.dataset.lire);lr.disabled=true;await envoyerIA("",{type:o.type,tmdb:o.tmdb,titre:o.titre},{prochain:true});lr.disabled=false;maj()}
});
document.getElementById("rc-texte").addEventListener("submit",async e=>{
  e.preventDefault();const i=document.getElementById("rc-t"),v=i.value.trim();if(!v)return;
  const d=await post("/w/tv/rc",{cmd:"texte",texte:v});msg(d.ok?"Texte envoyé à la télé.":(d.message||"Ouvre d'abord la recherche sur la télé."),d.ok?"":"err");if(d.ok)vib(12);
});
/* ---------- Demander à la TV ---------- */
let minuteurIA=null,dicteeArmee=false,derniereLg=0,occupe=false;
function boite(html){REPN.innerHTML=html;REPN.hidden=!html}
async function envoyerIA(texte,choix,params,confirmer){
  if(occupe){msg("Une demande est déjà en cours : patiente un instant.","err");return}   /* 29/12 : plus d'appui muet */
  occupe=true;clearTimeout(minuteurIA);
  boite(`<span class="detail">J'écoute la télé…</span>`);
  const d=await post("/w/tv/ia",{texte,choix,params,confirmer:!!confirmer});
  occupe=false;vib(d.ok?[10,30,10]:30);
  let h=`<div>${esc(d.message||"Fait.")}</div>`;
  if(d.confirmer&&d.candidats&&d.candidats.length){
    h+=`<div class="cands">`+d.candidats.map(c=>`<button type="button" class="cand" data-choix='${esc(JSON.stringify({choix:{type:c.type,tmdb:c.tmdb,titre:c.titre,annee:c.annee},params:d.params||{}}))}'>${urlOk(c.poster)?`<img src="${esc(c.poster)}" alt="">`:""}<span>${esc(c.titre)}${c.annee?" ("+esc(c.annee)+")":""}</span></button>`).join("")+`</div>`;
  }else if(d.confirmer&&d.choix){
    h+=`<div class="cands"><button type="button" class="cand prim" data-choix='${esc(JSON.stringify({choix:d.choix,params:d.params||{},confirmer:true}))}'>Oui, remplacer la lecture</button></div>`;
  }
  const su=d.suggestions&&d.suggestions.items;
  if(su&&su.length)h+=`<div class="sug">`+su.slice(0,8).map(c=>`<button type="button" data-fiche="${esc(c.type)}:${+c.tmdb}" aria-label="Fiche de ${esc(c.titre)}">${urlOk(c.poster)?`<img src="${esc(c.poster)}" alt="">`:""}<span>${esc(c.titre)}</span></button>`).join("")+`</div>`;
  boite(h);
  if(d.ui&&d.ui.section){const s=d.ui.section;setTimeout(()=>{D.close();if(s==="reprendre"){location.hash="#accueil"}else location.hash="#"+s},700)}
  if(d.ui&&d.ui.fiche){const f=d.ui.fiche;setTimeout(()=>{D.close();location.hash="#fiche/"+f.type+"/"+f.tmdb},700)}
  if(d.ok&&!d.ui)Q.value="";
  if(d.ok)setTimeout(maj,600);
  return d;
}
document.getElementById("rc-form").addEventListener("submit",e=>{e.preventDefault();const v=Q.value.trim();if(v){Q.blur();envoyerIA(v)}});
/* envoi automatique après une dictée : 1,5 s sans nouvelle saisie, seulement si le texte vient d'une dictée (bouton micro, ou gros ajout d'un coup) */
Q.addEventListener("input",()=>{
  const n=Q.value.length,ajout=n-derniereLg;derniereLg=n;clearTimeout(minuteurIA);
  if(ajout>=4)dicteeArmee=true;else if(ajout>0&&ajout<4&&!Q._armeeBouton)dicteeArmee=false;
  if(dicteeArmee&&n>=2&&!/[,;:]\s*$/.test(Q.value))minuteurIA=setTimeout(()=>{if(Q.value.trim()&&D.open){dicteeArmee=false;Q._armeeBouton=false;Q.blur();envoyerIA(Q.value.trim())}},1500);
});
Q.addEventListener("keydown",e=>{if(e.key==="Enter")clearTimeout(minuteurIA)});
(function(){
  const SR=window.SpeechRecognition||window.webkitSpeechRecognition,mic=document.getElementById("rc-mic");let rec=null;
  mic.addEventListener("click",()=>{
    vib(10);
    if(window.isSecureContext&&SR){
      try{
        if(rec){rec.stop();return}
        rec=new SR();rec.lang="fr-FR";rec.interimResults=true;rec.continuous=false;mic.style.borderColor="var(--accent)";AIDE.textContent="Je t'écoute…";
        rec.onresult=ev=>{let t="";for(const r of ev.results)t+=r[0].transcript;Q.value=t;derniereLg=t.length;if(ev.results[ev.results.length-1].isFinal){rec=null;mic.style.borderColor="";AIDE.textContent="";if(t.trim())envoyerIA(t.trim())}};
        rec.onerror=rec.onend=ev=>{rec=null;mic.style.borderColor="";if(!Q.value.trim()){AIDE.textContent="";}if(ev&&ev.error&&ev.error!=="no-speech"&&ev.error!=="aborted")msg("La dictée n'a pas pu démarrer : touche le micro du clavier.","err")};   /* 29/12 : plus d'appui muet */
        rec.start();return;
      }catch(e){rec=null;mic.style.borderColor=""}
    }
    Q._armeeBouton=true;dicteeArmee=true;Q.focus();AIDE.textContent="touche micro du clavier pour dicter";
  });
  Q.addEventListener("blur",()=>{Q._armeeBouton=false});
})();
/* ---------- raccourcis ---------- */
function chips(){
  const c=[["reprendre","Reprendre"],["ma-liste","Ma liste"]];
  if(!KIDS())c.push(["films","Films"],["series","Séries"],["seance","Séance"]);
  document.getElementById("rc-chips").innerHTML=c.map(x=>`<button type="button" data-sec="${x[0]}">${x[1]}</button>`).join("");
  const ok=o=>["bib","dispo","disponible","partiel"].includes(o.code)||o.source==="tv-kodi"||o.pct!=null;
  const rep=(typeof REP!=="undefined"&&REP.items||[]).filter(ok).slice(0,8),li=(typeof LISTE!=="undefined"&&LISTE.items||[]).filter(o=>ok(o)&&["bib","dispo","disponible","partiel"].includes(o.code)).slice(0,8);
  const tl=(titre,arr)=>arr.length?`<h3>${titre}</h3><div class="rc-liste">`+arr.map(o=>`<button type="button" data-lire='${esc(JSON.stringify({type:o.type,tmdb:o.tmdb,titre:o.titre}))}' aria-label="Lire ${esc(o.titre)} sur la TV">${urlOk(o.poster)?`<img src="${esc(o.poster)}" alt="" loading="lazy" decoding="async">`:""}<span>${esc(o.titre)}</span></button>`).join("")+`</div>`:"";
  document.getElementById("rc-listes").innerHTML=tl("Reprendre sur la TV",rep)+tl("Ma liste : lire sur la TV",li);
}
window.ouvrirRC=function(){if(!D.open)D.showModal();chips();sig="";maj()};
D.addEventListener("close",()=>{clearTimeout(T);clearTimeout(minuteurIA)});
document.getElementById("tv-pastille").onclick=window.ouvrirRC;
function hash(){if(location.hash==="#telecommande"){history.replaceState(null,"","#"+(typeof vueCour!=="undefined"?vueCour:"accueil"));window.ouvrirRC()}}
window.addEventListener("hashchange",hash);hash();
})();
