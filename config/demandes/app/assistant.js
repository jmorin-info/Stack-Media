/* assistant.js : « Demande à l'assistant » de la page 8480 (19/12/2026, chantier assistant-20261219 ; module serveur assistant.py).
   Chargé après tv.js ; réutilise $, esc, msg, j, profil, garder, ouvrirFiche, lireTV et le gestionnaire de clics [data-a] de la page (fiche, Demander, Ma liste…).
   Le modèle n'a aucun outil : une action sur la télé (lancer, pause, reprise, arrêt) n'est qu'une PROPOSITION affichée avec un bouton de confirmation. */
"use strict";
(function(){
const css=`
#as-barre{margin:0 0 14px}
#as-barre form{display:flex;gap:8px;align-items:center}
#as-barre input{flex:1;min-width:0;font:inherit;font-size:1rem;padding:11px 14px;border-radius:12px;border:1px solid var(--line);background:var(--card);color:var(--txt);min-height:46px}
#as-barre .micro,#as-dlg .micro{flex:none;width:46px;min-height:46px;border-radius:50%;padding:0;display:grid;place-items:center;font-size:1.25rem}
.micro[aria-pressed="true"]{background:var(--bad);color:#fff;border-color:var(--bad);animation:as-puls 1.1s infinite}
@keyframes as-puls{50%{box-shadow:0 0 0 8px #ff727233}}
#as-barre .sous{margin:6px 2px 0;font-size:12px;color:var(--dim)}
#d-panneau #as-barre .as-dicter,#as-barre .as-dicter{display:flex!important;align-items:center;gap:6px;font-size:14px;color:var(--t2,var(--dim));margin:8px 2px 0}
#as-barre .as-dicter>svg{width:16px;height:16px;flex:none}#as-barre .as-dicter .d-aide{margin:-12px 0 -12px -8px;flex:none;width:44px;height:44px}
#d-panneau #as-barre .as-dicter-i[hidden]{display:none!important}#as-barre .as-dicter-i{font-size:14px;line-height:1.45;color:var(--t2,var(--dim));margin:4px 2px 0}
#as-barre .micro[hidden],#as-dlg .micro[hidden],#d-micro[hidden]{display:none!important}
#d-micro{flex:none;width:44px;min-width:44px;height:44px;min-height:44px;border-radius:999px;padding:0;display:grid;place-items:center;background:var(--s2,var(--card));color:var(--t1,var(--txt));border:0}
#d-micro svg{width:22px;height:22px}#d-micro[aria-pressed="true"]{background:var(--bad);color:#fff;animation:as-puls 1.1s infinite}
dialog#as-dlg{width:min(680px,100%);max-width:100%;height:min(92dvh,900px);max-height:100dvh;margin:auto auto 0;border:1px solid var(--line);border-radius:18px 18px 0 0;background:var(--bg);color:var(--txt);padding:0;overflow:hidden}
dialog#as-dlg[open]{display:flex;flex-direction:column}
dialog#as-dlg::backdrop{background:#000a}
@media(min-width:760px){dialog#as-dlg{margin:auto;border-radius:18px;height:min(86dvh,820px)}}
#as-dlg .as-tete{display:flex;align-items:center;justify-content:space-between;padding:12px 14px;border-bottom:1px solid var(--line);flex:none}
#as-dlg .as-tete h3{margin:0;font-size:16px}
#as-fil{flex:1;overflow-y:auto;padding:12px 14px;display:flex;flex-direction:column;gap:12px;overscroll-behavior:contain}
.as-moi{align-self:flex-end;max-width:86%;background:var(--accent);color:var(--accent-txt);border-radius:16px 16px 4px 16px;padding:8px 12px;font-weight:600;overflow-wrap:anywhere}
.as-rep{align-self:stretch;display:flex;flex-direction:column;gap:8px}
.as-txt{background:var(--card);border:1px solid var(--line);border-radius:16px 16px 16px 4px;padding:10px 12px;overflow-wrap:anywhere}
.as-txt small{display:block;color:var(--dim);margin-top:4px}
.as-att{color:var(--dim)}
.as-att::after{content:"…";display:inline-block;animation:as-pts 1.2s steps(4) infinite;width:1em;overflow:hidden;vertical-align:bottom}
@keyframes as-pts{from{width:0}to{width:1.1em}}
.as-carte{display:grid;grid-template-columns:74px 1fr;gap:10px;background:var(--card);border:1px solid var(--line);border-radius:14px;padding:10px}
.as-carte .aff{width:74px;height:111px;border-radius:8px;object-fit:cover;background:var(--bg2);border:0;padding:0;display:block}
.as-carte .aff .sansimg{display:grid;place-items:center;height:100%;font-size:12px;color:var(--dim);padding:4px;text-align:center}
.as-carte h4{margin:0 0 2px;font-size:1rem;line-height:1.25}
.as-carte h4 span{color:var(--dim);font-weight:400}
.as-carte .ou{font-size:12px;color:var(--dim)}
.as-carte .rs{margin:4px 0 6px;font-size:14px}
.as-btn{display:flex;flex-wrap:wrap;gap:6px}
.as-btn button{min-height:40px;padding:6px 11px;font-size:14px}
.as-lec{grid-column:1/-1;font-size:14px}
.as-lec video{width:100%;border-radius:10px;margin-top:6px}
.as-conf{background:var(--card2);border:1px solid var(--accent);border-radius:14px;padding:12px;display:flex;flex-direction:column;gap:10px}
.as-conf .bt{display:flex;gap:8px}.as-conf .bt button{flex:1;min-height:46px;font-weight:700}
.as-conf .bt .ok{background:var(--accent);color:var(--accent-txt)}
.as-puces{display:flex;flex-wrap:wrap;gap:6px}
.as-puces button{min-height:38px;border-radius:999px;font-size:14px}
#as-dlg form{display:flex;gap:8px;padding:10px 12px calc(10px + env(safe-area-inset-bottom));border-top:1px solid var(--line);background:var(--bg);flex:none}
#as-dlg form input{flex:1;min-width:0;font:inherit;font-size:1rem;padding:10px 14px;border-radius:12px;border:1px solid var(--line);background:var(--card);color:var(--txt);min-height:46px}
#as-dlg form .env{min-height:46px;padding:0 16px;font-weight:700;background:var(--accent);color:var(--accent-txt);border-radius:12px}
#as-note{padding:0 14px 8px;margin:0;font-size:12px;color:var(--dim)}
`;
const st=document.createElement("style");st.textContent=css;document.head.appendChild(st);
const main=document.querySelector("main");if(!main)return;
const stock={get(k){try{return sessionStorage.getItem(k)}catch(e){return null}},set(k,v){try{sessionStorage.setItem(k,v)}catch(e){}}};
const SR=window.SpeechRecognition||window.webkitSpeechRecognition;
const SECURE=window.isSecureContext;
const VOIX=!!(SR&&SECURE);

/* barre sur la page */
const barre=document.createElement("section");barre.id="as-barre";barre.setAttribute("aria-label","Demande à l'assistant");
barre.innerHTML=`<form id="as-f0" autocomplete="off"><input id="as-q0" type="text" maxlength="300" enterkeyhint="send" placeholder="Demande à l'assistant : « un thriller court en 4K que je n'ai pas vu »" aria-label="Demande à l'assistant">
  <button type="button" class="micro" id="as-mic0" aria-label="Dicter la demande" aria-pressed="false" title="Dicter la demande">${ic("mic")}</button></form>`;
main.insertBefore(barre,main.firstChild);
/* lot 6 (22/12) : sur téléphone, l'exemple complet était coupé (« un thriller cour… ») : texte court, exemple affiché au toucher */
{const q0=barre.querySelector("#as-q0"),etroit=window.matchMedia("(max-width:520px)"),LONG=q0.placeholder;
 const maj=()=>{q0.placeholder=etroit.matches?(document.activeElement===q0?"« un thriller court en 4K »":"Une envie ? Demande à l'assistant"):LONG};
 maj();q0.addEventListener("focus",maj);q0.addEventListener("blur",maj);if(etroit.addEventListener)etroit.addEventListener("change",maj);}
/* fenêtre de conversation */
const dlg=document.createElement("dialog");dlg.id="as-dlg";dlg.setAttribute("aria-labelledby","as-titre");
dlg.innerHTML=`<div class="as-tete"><h3 id="as-titre">Assistant</h3><button type="button" id="as-fermer" aria-label="Fermer l'assistant">${ic("x","g")}</button></div>
  <div id="as-fil" role="log" aria-live="polite"></div><p id="as-note"></p>
  <form id="as-f1" autocomplete="off"><input id="as-q1" type="text" maxlength="300" enterkeyhint="send" placeholder="Ta demande…" aria-label="Ta demande à l'assistant">
  <button type="button" class="micro" id="as-mic1" aria-label="Dicter la demande" aria-pressed="false">${ic("mic")}</button><button class="env" type="submit">Envoyer</button></form>`;
document.body.appendChild(dlg);
const fil=dlg.querySelector("#as-fil");
const CTXs={dernier:null};let HIST=[],occupe=false,reco=null;

function notePied(){
  let t="Les propositions viennent de ta médiathèque, du streaming disponible et des sorties, jamais de la mémoire du modèle. Rien n'est lancé sans ton appui.";
  if(!SECURE)t+=" Micro indisponible sur cette adresse non sécurisée : utilise la touche micro de ton clavier, ou ouvre la page en HTTPS (voir l'aide).";
  else if(!SR)t+=" Reconnaissance vocale absente de ce navigateur : utilise la touche micro du clavier.";
  else t+=" La dictée est faite par ton navigateur (le téléphone peut l'envoyer à son fournisseur), pas par la station.";
  dlg.querySelector("#as-note").textContent=t;
  document.querySelectorAll("#as-barre .micro,#as-dlg .micro").forEach(b=>{if(!VOIX)b.title="Dicter avec la touche micro du clavier"});
}
notePied();
/* idees-vague2-a (26/12) : recherche à la voix dans la loupe. Micro intégré seulement s'il marche (reconnaissance vocale du navigateur ET adresse
   sécurisée) ; sinon aucun bouton micro inopérant : une ligne discrète renvoie au micro du clavier (dictée de l'iPhone, marche partout), le
   pourquoi derrière (i). La phrase dictée suit le même chemin qu'une phrase tapée : recherche de titres, ou l'assistant pour une envie. */
const IOS=/iPhone|iPad|iPod/.test(navigator.userAgent)||(navigator.platform==="MacIntel"&&navigator.maxTouchPoints>1);
if(!VOIX){
  barre.querySelectorAll(".micro").forEach(b=>b.hidden=true);dlg.querySelectorAll(".micro").forEach(b=>b.hidden=true);
  const p=document.createElement("p");p.className="sous as-dicter";
  p.innerHTML=`${ic("mic")}<span>Pour parler : touche le micro du clavier${IOS?" de l'iPhone":""}</span><button type="button" class="d-aide" aria-expanded="false" aria-controls="as-dicter-i" aria-label="Explication : parler au lieu d'écrire">${ic("info")}</button>`;
  const i=document.createElement("p");i.id="as-dicter-i";i.className="sous as-dicter-i";i.hidden=true;
  i.textContent=SECURE?"Ce navigateur ne sait pas écouter lui-même. Le micro du clavier écrit ce que tu dis dans le champ, puis touche Envoyer."
    :"Le micro de la page ne marche qu'avec l'adresse sécurisée de l'application. Le micro du clavier, lui, marche partout : il écrit ce que tu dis dans le champ, puis touche Envoyer.";
  p.querySelector("button").addEventListener("click",ev=>{i.hidden=!i.hidden;ev.currentTarget.setAttribute("aria-expanded",String(!i.hidden))});
  barre.appendChild(p);barre.appendChild(i);
}

const hm=m=>m;
function ajouterMoi(t){const d=document.createElement("div");d.className="as-moi";d.textContent=t;fil.appendChild(d);defiler()}
function defiler(){fil.scrollTop=fil.scrollHeight}
function nouvelleRep(){const d=document.createElement("div");d.className="as-rep";fil.appendChild(d);return d}
function texte(rep,t,petit){const d=document.createElement("div");d.className="as-txt";d.textContent=t;if(petit){const s=document.createElement("small");s.textContent=petit;d.appendChild(s)}rep.appendChild(d);return d}

function carteHtml(o,rep){
  const k=garder(Object.assign({},o,{_m:"assistant"}));
  const img=urlOk(o.poster)?`<img class="aff" data-a="fiche" data-k="${k}" src="${esc(o.poster)}" alt="" loading="lazy">`:`<button class="aff" data-a="fiche" data-k="${k}" aria-label="Fiche de ${esc(o.titre)}"><span class="sansimg">${esc(o.titre)}</span></button>`;
  const tech=(o.tech||[]).map(b=>`<span class="bd ${b==="DV FEL"?"fel":"tech"}">${esc(b)}</span>`).join(" ");
  let bt=`<button type="button" data-a="fiche" data-k="${k}">${+o.ouvre_saison?"Ouvrir la saison "+(+o.ouvre_saison):"Fiche"}</button>`;
  if(o.tv)bt+=o.type==="movie"?`<button type="button" data-as="tv" data-k="${k}">${ic("tv")} Lire sur la TV</button>`:`<button type="button" data-a="fiche" data-k="${k}">${ic("tv")} Épisodes</button>`;
  if(o.type==="movie"&&(o.ou==="mediatheque"||o.ou==="streaming"))bt+=`<button type="button" data-as="regarder" data-k="${k}">${ic("play")} Regarder maintenant</button>`;
  if(o.ou==="streaming"||o.code==="dispo")bt+=`<button type="button" class="prim" data-a="demander" data-k="${k}">${ic("download")} Télécharger</button>`;
  else if(o.ou==="a_venir")bt+=`<button type="button" data-a="prevenir" data-k="${k}">${ic("bell")} Me prévenir</button>`;
  bt+=o.dans_liste?`<button type="button" data-a="liste_retirer" data-k="${k}">${ic("check","l")} Dans ma liste</button>`:`<button type="button" data-a="liste_ajouter" data-k="${k}">${ic("plus")} Ma liste</button>`;
  return `<article class="as-carte">${img}<div><h4>${esc(o.titre)}${o.annee?` <span>(${+o.annee})</span>`:""}</h4>
    <div class="ou">${esc(o.ou_txt||"")}${o.statut_txt?" · "+esc(o.statut_txt):""}${o.duree_txt?" · "+esc(o.duree_txt):""}${o.ta_note?" · "+esc(o.ta_note):""} ${tech}</div>${o.raison&&o.raison!==o.ou_txt?`<p class="rs">${esc(o.raison)}</p>`:""}<div class="as-btn">${bt}</div></div><div class="as-lec" id="lec-${k.replace(/[^a-z0-9]/gi,"_")}"></div></article>`;
}
function rendreFinal(f,rep){
  rep.innerHTML="";
  if(f.intro)texte(rep,f.intro,f.repli?"Recherche classique : l'assistant intelligent n'est pas disponible pour l'instant ("+(f.raison_repli||"occupé")+").":"");
  else if(f.repli)texte(rep,"Recherche classique : l'assistant intelligent n'est pas disponible pour l'instant.");
  /* recherche par phrase (ia-autour-20261225) : pastilles « ce que j'ai compris », et les mots non compris dits clairement */
  {const cp=Array.isArray(f.compris)?f.compris.map(x=>x&&typeof x.libelle==="string"?x.libelle:"").filter(Boolean):[],
     nc=Array.isArray(f.non_compris)?f.non_compris.filter(x=>typeof x==="string"&&x.trim()).slice(0,6):[];
   if(cp.length||nc.length){const z=document.createElement("div");z.className="corrige";
     z.innerHTML=(cp.length?`<span class="cmp-l">J'ai compris</span>`+cp.map(t=>`<span class="cmp-p">${esc(t)}</span>`).join(""):"")
       +(nc.length?`<span class="cmp-non">Je n'ai pas compris : ${nc.map(t=>"« "+esc(t)+" »").join(", ")}.</span>`:"");rep.appendChild(z)}}
  if(f.message&&!f.action)texte(rep,f.message);
  if((f.rapport||f.lignes||f.conseil)&&window.v102Assistant)window.v102Assistant(rep,f);
  if(f.question){texte(rep,f.question);
    const p=document.createElement("div");p.className="as-puces";
    p.innerHTML=["Un film","Une série","Plutôt drôle","Plutôt sombre","Spectaculaire","Pour toute la famille"].map(x=>`<button type="button" data-as="puce">${x}</button>`).join("");rep.appendChild(p);
    CTXs.dernier={texte:f.texte||"",requete:f.requete,question:f.question}}
  else CTXs.dernier=null;
  if((f.items||[]).length){const w=document.createElement("div");w.className="as-rep";w.innerHTML=f.items.map(o=>carteHtml(o,rep)).join("");rep.appendChild(w)}
  if(f.garder){   // notes-20261222 : « J'adore » propose « Garder sur le disque » (suggestion, rien n'est copié sans appui)
    const c=document.createElement("div");c.className="as-conf";
    c.innerHTML=`<div>${esc(f.garder.texte||"")}</div><div class="bt"><button type="button" class="ok" data-as="garder-disque">${ic("hard-drive")} Garder sur le disque</button><button type="button" data-as="annuler">Plus tard</button></div>`;
    c._garder=f.garder;rep.appendChild(c)}
  if(f.remettre&&profil!=="enfants"){   // titre supprimé : « Le remettre » = le « Demander » habituel
    const c=document.createElement("div");c.className="as-conf";
    c.innerHTML=`<div>Tu veux le remettre dans la médiathèque ?</div><div class="bt"><button type="button" class="ok" data-as="remettre">${ic("rotate-ccw")} Le remettre</button><button type="button" data-as="annuler">Non</button></div>`;
    c._remettre=f.remettre;rep.appendChild(c)}
  if(f.action){
    const c=document.createElement("div");c.className="as-conf";
    const a=f.action;
    c.innerHTML=`<div>${esc(f.message||"")}</div><div class="bt"><button type="button" class="ok" data-as="confirmer">${a.tv==="lire"?ic("play")+" Lancer sur la télé":a.tv==="pause"?ic("pause")+" Mettre en pause":a.tv==="reprendre"?ic("play")+" Reprendre":ic("square")+" Arrêter"}</button><button type="button" data-as="annuler">Annuler</button></div>`;
    c._action=a;rep.appendChild(c)}
  if(!(f.items||[]).length&&!f.message&&!f.question&&!f.action&&!f.intro)texte(rep,"Je n'ai rien trouvé.");
  defiler();
}
let enCoursReq=null;
async function envoyer(t){
  t=(t||"").trim();if(!t)return;
  if(occupe){msg("L'assistant répond encore à ta demande précédente : patiente un instant.","err");return}   /* 29/12 : plus d'appui muet */
  if(!dlg.open)dlg.showModal();
  occupe=true;ajouterMoi(t);
  const rep=nouvelleRep();const att=texte(rep,"Réflexion");att.classList.add("as-att");
  HIST.push(t);HIST=HIST.slice(-8);stock.set("as-hist",JSON.stringify(HIST));
  const corps={texte:t,profil,contexte:CTXs.dernier};
  let final=null;
  try{
    const r=await fetch("/w/assistant",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify(corps)});
    if(r.status===401){location.reload();return}
    /* pwa-bugs-20261222 : 429 (trop de demandes), 400 (texte refusé), 5xx : « occupe » restait vrai et l'assistant ne répondait plus du tout
       jusqu'au rechargement de la page ; il est maintenant remis à zéro dans tous les cas (finally) */
    if(r.status===429){const d=await r.json().catch(()=>({}));rep.innerHTML="";texte(rep,d.message||"Trop de demandes : patiente une minute.");return}
    if(!r.ok||!r.body){const d=await r.json().catch(()=>({}));rep.innerHTML="";texte(rep,d.message||"L'assistant est indisponible pour l'instant. Utilise la recherche en haut de la page.");return}
    const lec=r.body.getReader(),dec=new TextDecoder();let tampon="";
    for(;;){
      const {value,done}=await lec.read();if(done)break;
      tampon+=dec.decode(value,{stream:true});
      let i;while((i=tampon.indexOf("\n"))>=0){
        const ligne=tampon.slice(0,i);tampon=tampon.slice(i+1);if(!ligne.trim())continue;
        let e;try{e=JSON.parse(ligne)}catch(x){continue}
        if(e.etape==="requete")att.textContent=e.source==="modèle"||e.source==="modele"?"Je cherche : "+(e.resume||"…"):"Recherche : "+(e.resume||"…");
        else if(e.etape==="resultats")att.textContent=e.n+" résultat"+(e.n>1?"s":"")+" · je choisis";
        else if(e.etape==="final"){final=e}
      }
    }
  }catch(x){rep.innerHTML="";texte(rep,"L'assistant est injoignable pour l'instant. Utilise la recherche en haut de la page.");return}
  finally{occupe=false}
  if(final){final.texte=t;rendreFinal(final,rep)}else{rep.innerHTML="";texte(rep,"Pas de réponse. Réessaie dans un instant.")}
}

/* micro : reconnaissance vocale du navigateur (contexte sécurisé exigé) */
function dicter(btn,champ){
  if(!VOIX){
    champ.focus();
    msg(SECURE?"Reconnaissance vocale indisponible ici : utilise la touche micro du clavier.":"Le micro est bloqué sur une page HTTP : ouvre la page en HTTPS (aide « Micro et HTTPS »), ou utilise la touche micro du clavier.");
    return}
  if(reco){try{reco.stop()}catch(e){}return}
  reco=new SR();reco.lang="fr-FR";reco.interimResults=true;reco.maxAlternatives=1;reco.continuous=false;
  btn.setAttribute("aria-pressed","true");let dernier="";
  reco.onresult=ev=>{dernier="";for(const r of ev.results)dernier+=r[0].transcript;champ.value=dernier.slice(0,300)};
  reco.onerror=ev=>{if(ev.error==="service-not-allowed")msg("Le micro de la page ne marche pas ici : touche le micro du clavier"+(IOS?" de l'iPhone":"")+".");else if(ev.error==="not-allowed")msg("Micro refusé : autorise-le dans les réglages du site.");else if(ev.error!=="no-speech"&&ev.error!=="aborted")msg("Dictée interrompue ("+ev.error+").")};
  reco.onend=()=>{btn.setAttribute("aria-pressed","false");const r=reco;reco=null;if(champ.value.trim()&&r&&dernier){champ.form.requestSubmit()}};
  try{reco.start()}catch(e){btn.setAttribute("aria-pressed","false");reco=null;msg("Le micro n'a pas pu démarrer : réessaie, ou utilise le micro du clavier.","err")}   /* 29/12 : plus d'appui muet */
}
function chauffe(){fetch("/w/assistant/chauffe",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:"{}"}).catch(()=>{})}
let chauffe_fait=0;
const q0=barre.querySelector("#as-q0"),q1=dlg.querySelector("#as-q1");
q0.addEventListener("focus",()=>{if(Date.now()-chauffe_fait>80000){chauffe_fait=Date.now();chauffe()}});
barre.querySelector("#as-f0").addEventListener("submit",e=>{e.preventDefault();const t=q0.value;q0.value="";envoyer(t)});
dlg.querySelector("#as-f1").addEventListener("submit",e=>{e.preventDefault();const t=q1.value;q1.value="";envoyer(t)});
barre.querySelector("#as-mic0").addEventListener("click",e=>{if(!VOIX&&!SECURE){dicter(e.currentTarget,q0);return}dicter(e.currentTarget,q0)});
dlg.querySelector("#as-mic1").addEventListener("click",e=>dicter(e.currentTarget,q1));
/* idees-vague2-a : micro dans la loupe (seulement si la voix marche). Une envie (« un film court en 4K que je n'ai pas vu ») va à l'assistant ;
   un titre (« Astérix ») va à la recherche de titres. Rien d'autre : chercher et proposer, aucune action nouvelle. */
const ENVIE=/^(?:un|une|des|du|quelque|je|j'|on|propose|trouve|montre|cherche|mets|donne|recommande|conseille|qu'est|quoi)(?![\p{L}])|(?<![\p{L}])(?:films?|séries?|dessins? animés?|documentaires?|pas vu|déjà vu|4k|courte?|ce soir|drôle|à regarder|comme)(?![\p{L}])/iu;
function versLoupe(t){
  t=String(t||"").trim().slice(0,300);if(!t)return;
  const q=document.getElementById("q");
  if(ENVIE.test(t)&&t.split(/\s+/).length>=2||!q){q0.value=t;barre.querySelector("#as-f0").requestSubmit();return}
  q.value=t;window._immediat=true;q.dispatchEvent(new Event("input"));window._immediat=false;q.blur();
}
window.assistantVersLoupe=versLoupe;
if(VOIX){const rech=document.querySelector(".recherche"),q=document.getElementById("q");
  if(rech&&q&&!document.getElementById("d-micro")){
    barre.querySelectorAll("#as-mic0").forEach(b=>b.hidden=true);   /* un seul micro dans la loupe */
    const b=document.createElement("button");b.type="button";b.id="d-micro";b.setAttribute("aria-label","Chercher à la voix");b.setAttribute("aria-pressed","false");b.innerHTML=ic("mic");
    const an=document.getElementById("d-annuler");rech.insertBefore(b,an||null);
    const tampon={value:"",form:{requestSubmit(){versLoupe(tampon.value)}},focus(){}};
    b.addEventListener("click",()=>{tampon.value="";dicter(b,tampon)});
  }}
dlg.querySelector("#as-fermer").addEventListener("click",()=>dlg.close());
dlg.addEventListener("click",e=>{if(e.target===dlg)dlg.close()});
dlg.addEventListener("close",()=>{if(reco){try{reco.abort()}catch(e){}}});
q0.addEventListener("click",()=>{});

/* actions des cartes et confirmations */
async function post(url,corps){
  try{const r=await fetch(url,{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify(corps)});return await r.json()}catch(e){return {ok:false,message:"Service injoignable"}}
}
async function tvCmd(action){
  try{const r=await fetch("/w/tv",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify({action,profil})});return await r.json()}catch(e){return {ok:false,message:"Service injoignable"}}
}
dlg.addEventListener("click",async e=>{
  const b=e.target.closest("[data-as]");if(!b)return;
  const a=b.dataset.as;
  if(a==="puce"){envoyer(b.textContent);return}
  if(a==="annuler"){const c=b.closest(".as-conf");if(c)c.remove();return}
  if(a==="garder-disque"||a==="remettre"){
    const c=b.closest(".as-conf"),x=c&&(c._garder||c._remettre);if(!x)return;
    if(a==="garder-disque"&&!await confirmerPage("Garder « "+(x.titre||"ce titre")+" » sur le disque ?\nCopie à l'identique, vérifiée ; elle se met en pause pendant les lectures sur la télé."))return;
    if(a==="remettre"&&!await confirmerPage("Remettre « "+(x.titre||"ce titre")+" » dans la médiathèque ? Le titre est redemandé."))return;
    b.disabled=true;
    const d=a==="remettre"?await post("/w/action",{action:"demander",type:x.type,tmdb:+x.tmdb,profil}):await post("/w/garder-local",{type:x.type,tmdb:+x.tmdb,action:"garder",profil:"parent",origine:"8480"});
    msg(d.message||d.erreur||(d.ok?"Fait.":"Refusé."),d.ok===false?"err":"ok");c.querySelector(".bt").replaceWith(Object.assign(document.createElement("div"),{textContent:d.ok===false?"Refusé.":"Demandé."}));
    return}
  if(a==="confirmer"){
    const c=b.closest(".as-conf"),act=c&&c._action;if(!act)return;
    b.disabled=true;
    if(act.tv==="lire"){await window.lireTV(Object.assign({type:act.lire.type,tmdb:act.lire.tmdb,titre:act.lire.titre,annee:act.lire.annee},{}),act.lire.s,act.lire.e,b);c.querySelector(".bt").remove()}
    else{const d=await tvCmd(act.tv);msg(d.ok?"Fait.":(d.message||"La télé n'a pas répondu."));const p=document.createElement("div");p.innerHTML=d.ok?ic("check","l")+" Fait.":esc(d.message||"Pas fait.");c.querySelector(".bt").replaceWith(p)}
    return}
  const o=b.dataset.k&&typeof CARTES!=="undefined"?CARTES.get(b.dataset.k):null;if(!o)return;
  if(a==="tv"){window.lireTV(o,1,1,b);return}
  if(a==="regarder"){
    const zone=b.closest(".as-carte").querySelector(".as-lec");zone.innerHTML="Recherche de la meilleure version en cache…";b.disabled=true;
    let r;try{r=await j(`/w/regarder?type=${o.type}&tmdb=${o.tmdb}&profil=${profil}`)}catch(x){r={ok:false,message:"service injoignable"}}
    b.disabled=false;
    if(!r.ok){zone.textContent="Pas de lecture immédiate : "+(r.message||"aucune version disponible")+". Utilise « Télécharger » ou « Me prévenir ».";return}
    const abs=location.origin+r.lien,ios=/iPhone|iPad|iPod/.test(navigator.userAgent),and=/Android/.test(navigator.userAgent);
    const vlc=ios?`vlc-x-callback://x-callback-url/stream?url=${encodeURIComponent(abs)}`:and?`intent:${abs}#Intent;package=org.videolan.vlc;type=video/*;end`:`vlc://${abs}`;
    zone.innerHTML=`<div>${esc(r.qualite||"")} · ${esc(r.langue_txt||"")} · lien valable ${r.valable_min||40} min</div><div class="as-btn"><a class="lien" href="${esc(vlc)}">Ouvrir dans VLC</a><button type="button" data-as="ici" data-l="${esc(r.lien)}">Lire ici</button></div>`;
    return}
  if(a==="ici"){const z=b.closest(".as-lec");const v=document.createElement("video");v.controls=true;v.autoplay=true;v.playsInline=true;v.src=b.dataset.l;v.onerror=()=>{z.insertAdjacentHTML("beforeend","<div>Format non lisible par ce navigateur : utilise VLC.</div>")};z.appendChild(v)}
});
/* l'historique court survit au rechargement de la page (stockage de session, sans les réponses) */
try{HIST=JSON.parse(stock.get("as-hist")||"[]").slice(-8)}catch(e){HIST=[]}
if(HIST.length){const p=document.createElement("div");p.className="as-puces";p.style.margin="6px 0 0";p.innerHTML=HIST.slice(-3).reverse().map(t=>`<button type="button" class="puce" data-as-h>${esc(t.slice(0,60))}</button>`).join("");barre.appendChild(p);p.addEventListener("click",e=>{const b=e.target.closest("[data-as-h]");if(b)envoyer(b.textContent)})}
window.assistantDemander=envoyer;
})();
