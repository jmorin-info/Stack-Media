/* vus.js : état vu / en cours / non vu, actions « Marquer vu / non vu / Reprendre du début », notes modifiables partout, vue « Mes notes »,
   « Annuler » de quelques secondes (chantier pwa-vus-20261222 ; module serveur vus.py ; écritures sur la box par la station, scripts/vus-appliquer.py).
   Chargé après notes.js ; réutilise $, esc, j, msg, ic, profil, CARTES, garder, ouvrirFiche, REP, VIT, rendreReprendre, noterTitre.
   Épuration (refonte à venir) : AUCUN bouton permanent ajouté sur les lignes d'épisodes : un indicateur discret (rond vide, coche, anneau de progression,
   sablier) qu'on touche, ou un appui long sur la ligne, ouvre un menu d'actions ; un seul bouton « … » par fiche (ligne d'état sous le titre) et un
   dans l'en-tête « Saisons et épisodes ». Profil Enfants : ni état vu ni actions vu (le serveur refuse aussi), seulement ses notes. */
"use strict";
(function(){
const SPRITE=`<svg xmlns="http://www.w3.org/2000/svg" width="0" height="0" style="position:absolute" aria-hidden="true" focusable="false">
<symbol id="i-eye-off" viewBox="0 0 24 24"><path d="M10.733 5.076a10.744 10.744 0 0 1 11.205 6.575 1 1 0 0 1 0 .696 10.747 10.747 0 0 1-1.444 2.49"/><path d="M14.084 14.158a3 3 0 0 1-4.242-4.242"/><path d="M17.479 17.499a10.75 10.75 0 0 1-15.417-5.151 1 1 0 0 1 0-.696 10.75 10.75 0 0 1 4.446-5.143"/><path d="m2 2 20 20"/></symbol>
<symbol id="i-circle" viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"/></symbol>
<symbol id="i-undo-2" viewBox="0 0 24 24"><path d="M9 14 4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 5.5 5.5a5.5 5.5 0 0 1-5.5 5.5H11"/></symbol>
<symbol id="i-ban" viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"/><path d="m4.9 4.9 14.2 14.2"/></symbol>
<symbol id="i-list-checks" viewBox="0 0 24 24"><path d="m3 17 2 2 4-4"/><path d="m3 7 2 2 4-4"/><path d="M13 6h8"/><path d="M13 12h8"/><path d="M13 18h8"/></symbol>
<symbol id="i-list-x" viewBox="0 0 24 24"><path d="M11 12H3"/><path d="M16 6H3"/><path d="M16 18H3"/><path d="m19 10-4 4"/><path d="m15 10 4 4"/></symbol>
</svg>`;
document.body.insertAdjacentHTML("afterbegin",SPRITE);
const css=`
.vu-ligne{display:flex;align-items:center;gap:6px 10px;flex-wrap:wrap;margin:8px 0 2px;padding:0;background:none;border:0;color:var(--dim);font-size:14px;text-align:left;min-height:44px;cursor:pointer;width:100%}
.vu-ligne .vu-p{display:inline-flex;align-items:center;gap:5px}
.vu-ligne .vu-p svg{width:16px;height:16px}
.vu-ligne .vu-p.vu svg{color:var(--ok)}.vu-ligne .vu-p.encours svg,.vu-ligne .vu-p.note svg{color:var(--accent)}.vu-ligne .vu-p.aime_pas svg{color:var(--orange)}
.vu-ligne .vu-p b{color:var(--txt);font-weight:600}
.vu-ligne .vu-plus{margin-left:auto;display:inline-grid;place-items:center;width:44px;height:36px;border-radius:999px;border:1px solid var(--line);color:var(--txt)}
.vu-ligne .vu-plus svg{width:20px;height:20px}
.vu-saison{display:flex;align-items:center;gap:8px;margin:-2px 0 8px;font-size:14px;color:var(--dim);min-height:44px}
.vu-saison .vu-txt{flex:1;min-width:0}.vu-saison b{color:var(--txt);font-weight:600}
.vu-saison button{flex:none;display:inline-grid;place-items:center;width:44px;height:36px;padding:0;border-radius:999px}
.vu-barre{height:3px;background:var(--line);border-radius:2px;overflow:hidden;margin-top:4px}.vu-barre i{display:block;height:100%;background:var(--accent)}
.ep .no{display:flex;flex-direction:column;align-items:flex-start;gap:3px}
.vu-ind{display:inline-grid;place-items:center;width:28px;height:28px;margin:-4px 0 -4px -4px;padding:0;border-radius:999px;color:var(--dim);cursor:pointer;-webkit-tap-highlight-color:transparent;position:relative}
.vu-ind::after{content:"";position:absolute;inset:-8px}
.vu-ind svg{width:18px;height:18px}
.vu-ind.vu{color:var(--ok)}.vu-ind.encours{color:var(--accent)}.vu-ind.attente{color:var(--accent)}
.vu-ind .anneau{width:18px;height:18px;transform:rotate(-90deg)}
.vu-ind:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.ep.vu-long{background:color-mix(in srgb,var(--accent) 10%,transparent)}
.ep,.vu-tuile-long{-webkit-touch-callout:none}
.vu-attente{display:flex;align-items:center;gap:8px;flex-wrap:wrap;font-size:14px;color:var(--accent);border-left:3px solid var(--accent);padding:4px 10px;margin:0 0 8px}
.vu-attente>span{flex:1 1 180px;min-width:0}.vu-attente>svg{width:18px;height:18px;flex:none}
.vu-attente button{min-height:36px;padding:4px 12px;font-size:14px}
dialog.vu-feuille{position:fixed;inset:auto 0 0 0;margin:0 auto;width:100%;max-width:560px;max-height:88dvh;border:1px solid #333338;border-bottom:0;border-radius:18px 18px 0 0;background:#0d0d0f;color:var(--txt);padding:8px 0 calc(10px + env(safe-area-inset-bottom));box-shadow:0 16px 40px rgba(0,0,0,.7);overflow:auto}
dialog.vu-feuille::backdrop{background:#000a}
dialog.vu-feuille:focus,dialog#mes-notes:focus{outline:none}
@media(min-width:700px){dialog.vu-feuille{inset:0;margin:auto;border-radius:18px;border-bottom:1px solid #333338;max-height:80vh}}
.vu-feuille .vf-tete{padding:10px 18px 8px;border-bottom:1px solid var(--line)}
.vu-feuille .vf-tete h3{margin:0;font-size:16px}.vu-feuille .vf-tete p{margin:3px 0 0;color:var(--dim);font-size:14px;line-height:1.35}
.vu-feuille .vf-l{display:flex;flex-direction:column;padding:6px}
.vu-feuille .vf-l>button{display:flex;align-items:center;justify-content:flex-start;gap:14px;width:100%;min-height:52px;padding:8px 12px;border:0;background:none;color:var(--txt);text-align:left;border-radius:10px;font:inherit;font-size:16px}
.vu-feuille .vf-l>button:hover,.vu-feuille .vf-l>button:focus-visible{background:var(--card2)}
.vu-feuille .vf-l>button svg{width:20px;height:20px;flex:none;color:var(--accent)}
.vu-feuille .vf-l>button>span{flex:1;min-width:0}
.vu-feuille .vf-l>button small{display:block;color:var(--dim);font-size:12px;margin-top:1px}
.vu-feuille .vf-l>button[aria-current="true"]{color:var(--accent);font-weight:600}
.vu-feuille .vf-sep{height:1px;background:var(--line);margin:4px 12px}
.vu-feuille .vf-titre{font-size:12px;letter-spacing:.06em;text-transform:uppercase;color:var(--dim);padding:8px 12px 2px}
.vu-feuille .vf-conf{padding:12px 18px;display:flex;flex-direction:column;gap:10px;font-size:14px;line-height:1.4}
.vu-feuille .vf-conf .vf-m{color:var(--dim);font-size:14px;border-left:3px solid var(--accent);padding:2px 10px}
.vu-feuille .vf-conf .bt{display:flex;gap:8px}.vu-feuille .vf-conf .bt button{flex:1;min-height:48px;border-radius:12px}
.vu-feuille .vf-notes{display:flex;gap:6px;padding:4px 12px 8px}
.vu-feuille .vf-notes button{flex:1;display:flex;flex-direction:column;align-items:center;gap:3px;min-height:56px;border-radius:14px;font-size:12px;background:transparent;border:1px solid var(--line);color:var(--txt)}
.vu-feuille .vf-notes button svg{width:20px;height:20px}
.vu-feuille .vf-notes button[aria-pressed="true"]{background:var(--accent);color:var(--accent-txt);border-color:var(--accent);font-weight:700}
.vu-feuille .vf-notes button[aria-pressed="true"][data-vn="aime_pas"]{background:var(--b-orange);color:#ffd2a8;border-color:var(--orange)}
.vu-toast{position:fixed;left:50%;bottom:calc(var(--nav-h,60px) + 14px + env(safe-area-inset-bottom));transform:translateX(-50%);z-index:70;display:flex;align-items:center;gap:12px;
  background:#0d0d0ff7;color:var(--txt);border:1px solid #3a3a40;border-left:3px solid var(--accent);border-radius:12px;padding:8px 8px 8px 14px;width:min(92vw,480px);box-sizing:border-box;
  box-shadow:var(--ombre);font-size:14px;line-height:1.3;margin:0;inset:auto auto calc(var(--nav-h,60px) + 14px + env(safe-area-inset-bottom)) 50%}
.vu-toast>span{flex:1;min-width:0}
.vu-toast button{flex:none;min-height:40px;padding:6px 14px;border-radius:999px;font-weight:650;color:var(--accent);background:transparent;border:1px solid var(--accent);display:inline-flex;gap:6px;align-items:center}
.vu-toast button svg{width:16px;height:16px}
@media(min-width:900px){.vu-toast{bottom:24px;inset:auto auto 24px 50%}}
.nt-etat{display:flex;flex-direction:column;gap:2px;font-size:14px}
.nt-etat b{font-weight:650}.nt-etat .aime_pas{color:var(--orange)}.nt-etat .aime,.nt-etat .adore,.nt-etat .moyen{color:var(--accent)}
.nt-etat small{color:var(--dim);font-size:12px}
.nt-liens{display:flex;gap:4px 16px;flex-wrap:wrap}
.nt-liens button{background:none;border:0;padding:6px 0;min-height:40px;color:var(--accent);font-size:14px;font-weight:600;display:inline-flex;gap:6px;align-items:center}
.nt-liens button svg{width:16px;height:16px}
dialog#mes-notes{width:100%;max-width:760px;height:100dvh;max-height:100dvh;margin:0 auto;padding:0;border:0;background:var(--bg);color:var(--txt)}
@media(min-width:800px){dialog#mes-notes{height:auto;max-height:88vh;margin:auto;border:1px solid #333338;border-radius:18px}}
dialog#mes-notes::backdrop{background:#000c}
#mes-notes .mn-tete{position:sticky;top:0;z-index:2;background:var(--bg);padding:calc(10px + env(safe-area-inset-top)) 16px 8px;border-bottom:1px solid var(--line)}
#mes-notes .mn-tete h2{margin:0 0 2px;font-size:20px;display:flex;align-items:center;gap:10px}
#mes-notes .mn-tete h2 .n{color:var(--dim);font-weight:400;font-size:14px}
#mes-notes .mn-fermer{margin-left:auto;width:44px;height:44px;display:inline-grid;place-items:center;padding:0;border-radius:999px}
#mes-notes .mn-sous{color:var(--dim);font-size:14px;margin:0 0 8px}
#mes-notes .mn-f{display:flex;gap:6px;overflow-x:auto;scrollbar-width:none;padding-bottom:4px}
#mes-notes .mn-f button{flex:none;min-height:40px;padding:4px 12px;border-radius:999px;font-size:14px;display:inline-flex;align-items:center;gap:6px}
#mes-notes .mn-f button svg{width:15px;height:15px}
#mes-notes .mn-f button[aria-pressed="true"]{background:var(--accent);color:var(--accent-txt);border-color:var(--accent)}
#mes-notes .mn-outils{display:flex;gap:8px;margin-top:6px}
#mes-notes .mn-outils input,#mes-notes .mn-outils select{min-height:42px;background:var(--card);color:var(--txt);border:1px solid var(--line);border-radius:10px;padding:6px 10px;font:inherit;font-size:14px}
#mes-notes .mn-outils input{flex:1;min-width:0}
#mes-notes .mn-corps{padding:10px 12px calc(20px + env(safe-area-inset-bottom));display:flex;flex-direction:column;gap:8px}
.mn-ligne{display:grid;grid-template-columns:52px minmax(0,1fr);gap:10px;background:var(--card);border:1px solid var(--line);border-radius:14px;padding:8px;align-items:center}
.mn-ligne .aff{width:52px;aspect-ratio:2/3;border-radius:7px;object-fit:cover;background:var(--bg2);display:block;border:0;padding:0;cursor:pointer}
.mn-ligne .aff span{display:grid;place-items:center;height:100%;font-size:12px;color:var(--dim);padding:2px;text-align:center}
.mn-ligne .t{margin:0;font-size:16px;line-height:1.25;background:none;border:0;padding:0;color:var(--txt);text-align:left;font-weight:600;min-height:0;cursor:pointer}
.mn-ligne .t span{color:var(--dim);font-weight:400}
.mn-ligne .q{font-size:12px;color:var(--dim);margin:1px 0 6px}
.mn-ligne .q b{font-weight:600}.mn-ligne .q b.aime_pas{color:var(--orange)}.mn-ligne .q b.aime,.mn-ligne .q b.adore,.mn-ligne .q b.moyen{color:var(--accent)}
.mn-ligne .nt-rang{display:flex;gap:6px;flex-wrap:nowrap}
.mn-ligne .nt-rang button{flex:1 1 0;min-width:0;display:inline-flex;align-items:center;justify-content:center;gap:5px;min-height:44px;padding:4px;border-radius:12px;font-size:12px;white-space:nowrap;background:transparent;border:1px solid var(--line);color:var(--txt)}
.mn-ligne .nt-rang button svg{width:18px;height:18px;flex:none}
.mn-ligne .nt-rang button[aria-pressed="true"]{background:var(--accent);color:var(--accent-txt);border-color:var(--accent);font-weight:700}
.mn-ligne .nt-rang button[aria-pressed="true"][data-vn="aime_pas"]{background:var(--b-orange);color:#ffd2a8;border-color:var(--orange)}
@media(max-width:400px){.mn-ligne .nt-rang button:not([aria-pressed="true"]) .nt-l{display:none}}
.mn-ligne .nt-rang button[aria-pressed="true"]{flex:1.8 1 0}.mn-ligne .nt-rang .nt-l{overflow:hidden;text-overflow:ellipsis}
#mes-notes .mn-outils select{-webkit-appearance:none;appearance:none;padding-right:12px}
.mn-ligne.retiree{opacity:.55}
.mn-vide{color:var(--dim);padding:30px 10px;text-align:center}
.mn-masques h3{font-size:16px;margin:14px 0 6px}
.mn-masques .mn-m{display:flex;align-items:center;gap:10px;padding:6px 0;border-top:1px solid var(--line);font-size:14px}
.mn-masques .mn-m span{flex:1;min-width:0}.mn-masques .mn-m button{min-height:40px;padding:4px 12px;font-size:14px}
`;
const st=document.createElement("style");st.textContent=css;document.head.appendChild(st);

/* ---------- utilitaires ---------- */
const NIV=[{k:"aime_pas",i:"thumbs-down",l:"Je n'aime pas",c:"Tu n'as pas aimé"},{k:"aime",i:"thumbs-up",l:"J'aime",c:"Tu as aimé"},{k:"adore",i:"heart",l:"J'adore",c:"Tu as adoré"}];
const LIBN={aime_pas:"Je n'aime pas",aime:"J'aime",adore:"J'adore",moyen:"Moyen"};
const post=async(url,corps)=>{
  try{const r=await fetch(url,{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify(Object.assign({profil},corps))});
    return await r.json()}catch(e){return {ok:false,message:"Échec : la station ne répond pas."}}
};
const ee=n=>String(n).padStart(2,"0");
const enfants=()=>profil==="enfants";
const dialogOuvert=()=>[...document.querySelectorAll("dialog[open]")].pop()||null;

/* « Annuler » de quelques secondes : au premier plan, même au-dessus d'une fiche ouverte */
let TOAST=null;
function annulable(texte,annuler,duree){
  if(TOAST){clearTimeout(TOAST.t);TOAST.el.remove();TOAST=null}
  const el=document.createElement("div");el.className="vu-toast";el.setAttribute("role","status");
  el.innerHTML=`<span>${esc(texte)}</span>${annuler?`<button type="button">${ic("undo-2")} Annuler</button>`:""}`;
  (dialogOuvert()||document.body).appendChild(el);
  const m=document.getElementById("msg");if(m)m.style.display="none";   /* un seul message à la fois */   /* une fenêtre modale rend inerte tout ce qui est hors d'elle (popover compris) : le message va DANS la fenêtre ouverte */
  const fin=()=>{if(TOAST&&TOAST.el===el){clearTimeout(TOAST.t);TOAST=null}el.remove()};
  TOAST={el,t:setTimeout(fin,duree||7000)};
  if(annuler)el.querySelector("button").addEventListener("click",async()=>{fin();await annuler()});
  return fin;
}
window.annulable=annulable;
window.vusFiche=()=>FI;   // pwa-design-20261223b : épisode à reprendre, lu par design.js (« Reprendre S1 É3 » en tête de fiche)

/* feuille d'actions (bas d'écran) : liste d'actions, étape de confirmation, rangée de notes */
let FEUILLE=null;
function feuille(titre,sous,items){
  if(!FEUILLE){FEUILLE=document.createElement("dialog");FEUILLE.className="vu-feuille";FEUILLE.setAttribute("aria-label","Actions");
    FEUILLE.addEventListener("click",e=>{if(e.target===FEUILLE)FEUILLE.close()});document.body.appendChild(FEUILLE)}
  const rendre=()=>{
    FEUILLE.innerHTML=`<div class="vf-tete"><h3>${esc(titre)}</h3>${sous?`<p>${sous}</p>`:""}</div><div class="vf-l">${items.map((x,i)=>
      x.sep?`<div class="vf-sep"></div>`:x.titre?`<div class="vf-titre">${esc(x.titre)}</div>`:x.html?x.html:
      `<button type="button" data-i="${i}"${x.actif?` aria-current="true"`:""}>${ic(x.ic||"chevron-right")}<span>${esc(x.l)}${x.sous?`<small>${esc(x.sous)}</small>`:""}</span></button>`).join("")}
      <button type="button" data-fermer-f>${ic("x")}<span>Fermer</span></button></div>`;
  };
  rendre();
  FEUILLE.onclick=async e=>{
    if(e.target===FEUILLE)return;
    if(e.target.closest("[data-fermer-f]")){FEUILLE.close();return}
    const vn=e.target.closest("[data-vn]");if(vn&&FEUILLE._note){FEUILLE._note(vn.dataset.vn,vn);return}
    const b=e.target.closest("button[data-i]");if(!b)return;
    const x=items[+b.dataset.i];if(!x||!x.fn)return;
    if(x.confirmer){
      FEUILLE.innerHTML=`<div class="vf-tete"><h3>${esc(x.l)}</h3></div><div class="vf-conf"><div>${x.confirmer}</div>${x.menage?`<div class="vf-m">${esc(x.menage)}</div>`:""}
        <div class="bt"><button type="button" data-retour>Retour</button><button type="button" class="prim" data-ok>${esc(x.ok||"Confirmer")}</button></div></div>`;
      FEUILLE.querySelector("[data-retour]").onclick=ev=>{ev.stopPropagation();rendre()};
      FEUILLE.querySelector("[data-ok]").onclick=async ev=>{ev.stopPropagation();FEUILLE.close();await x.fn()};
      FEUILLE.querySelector("[data-ok]").focus();
      return;
    }
    FEUILLE.close();await x.fn();
  };
  FEUILLE._note=null;
  if(!FEUILLE.open)FEUILLE.showModal();
  const p=FEUILLE.querySelector(".vf-l button");if(p&&!window.navClavier)FEUILLE.focus();
  return FEUILLE;
}

/* ---------- notes : poser / changer / retirer avec « Annuler » ---------- */
async function poserNote(o,niveau){
  const d=await post("/w/noter",{type:o.type,tmdb:+o.tmdb,niveau,titre:o.titre||"",annee:o.annee||null});
  return d;
}
function texteNote(niveau,titre){
  return niveau==="aucune"?`Note retirée${titre?` : « ${titre} »`:""}.`:`${titre?`« ${titre} » : `:""}${LIBN[niveau]||niveau}.`;
}
/* appelé par notes.js après chaque note posée (fiche et rangée « À noter ») : propose « Annuler » */
window.apresNote=(o,niveau,avant,d)=>{
  annulable(texteNote(niveau,o.titre)+(niveau==="aime_pas"?" Plus proposé dans les suggestions.":""),async()=>{
    const r=await poserNote(o,avant||"aucune");
    msg(r.ok?"Annulé : note d'avant remise.":(r.message||"Échec"),r.ok?"ok":"err");
    rafraichirNotes(o);
  });
};
function rafraichirNotes(o){
  if(window.chargerANoter)window.chargerANoter();
  if($("#fiche").open&&window.rendreNoteFiche&&FI&&FI.o&&+FI.o.tmdb===+o.tmdb&&FI.o.type===o.type)window.rendreNoteFiche(FI.o);
  if(MN&&MN.open)chargerMesNotes();
  setTimeout(majLigne,600);
}

/* ---------- fiche : ligne d'état sous le titre (vu + note) et bloc « Ta note » explicite ---------- */
let FI=null;   // {o, d (état vu), note}
const ST=new Map();   // état vu par « type:tmdb »
async function lireEtat(o,force){
  const k=o.type+":"+o.tmdb;
  if(!force&&ST.has(k)&&Date.now()-ST.get(k)._t<4000)return ST.get(k);
  let d;try{d=await j(`/w/vus/etat?type=${o.type}&tmdb=${o.tmdb}&profil=${profil}`)}catch(e){return null}
  if(!d||d.ok===false)return null;
  d._t=Date.now();ST.set(k,d);return d;
}
function niveauDuBloc(){
  const b=document.querySelector('#nt-bloc button[data-n][aria-pressed="true"]');return b?b.dataset.n:"";
}
function etatTxt(d,o){
  if(!d||!d.connu)return null;
  if(o.type==="movie"){const f=d.film||{};
    if(f.attente)return {c:"encours",i:"hourglass",t:`En attente : ${f.attente==="vu"?"marquer vu":f.attente==="nonvu"?"marquer non vu":"reprendre du début"}`};
    if(f.etat==="vu")return {c:"vu",i:"circle-check",t:`Vu${f.vu_le?` le ${f.vu_le}`:""}`};
    if(f.etat==="encours")return {c:"encours",i:"circle-play",t:`En cours : ${f.pct} %, reste ${f.reste_min} min`};
    return {c:"nonvu",i:"circle",t:"Pas encore vu"};}
  const s=d.serie||{},p=s.prochain;
  if(d.attente&&d.attente.length)return {c:"encours",i:"hourglass",t:`${d.attente.length} action${d.attente.length>1?"s":""} en attente`};
  if(!s.total)return null;
  if(s.vus>=s.total)return {c:"vu",i:"circle-check",t:`Tout vu (${s.total} épisode${s.total>1?"s":""})${s.suite?" · "+s.suite:""}`};
  if(!s.vus&&!(p&&p.entame))return {c:"nonvu",i:"circle",t:`Pas encore commencé · ${s.total} épisodes`};
  return {c:"encours",i:"circle-play",t:`${s.vus} épisode${s.vus>1?"s":""} vu${s.vus>1?"s":""} sur ${s.total}${p&&p.entame?` · Reprendre à S${+p.s} É${+p.e} (${p.pct} %)`:s.suite?" · "+s.suite:p?` · Prochain épisode : S${+p.s} É${+p.e}`:""}`};   // pwa-suite-20261224 : même vocabulaire que la saison
}
function majLigne(){
  if(!FI||!$("#fiche").open)return;
  const zone=document.querySelector("#f-corps .fiche-in > div");if(!zone)return;
  let l=document.getElementById("vu-ligne");
  if(!l){l=document.createElement("button");l.type="button";l.id="vu-ligne";l.className="vu-ligne";zone.appendChild(l)}
  else if(l.parentNode!==zone)zone.appendChild(l);
  const e=enfants()?null:etatTxt(FI.d,FI.o);
  const n=niveauDuBloc();
  const ni=NIV.find(x=>x.k===n);
  const parts=[];
  if(e)parts.push(`<span class="vu-p ${e.c}">${ic(e.i)} <b>${esc(e.t)}</b></span>`);
  else if(FI.d&&FI.d.kodi===false&&!enfants())parts.push(`<span class="vu-p">${ic("wifi-off")} État vu : télé injoignable</span>`);
  const seule=window.sansTmdb&&window.sansTmdb(FI.o);   // lot Télé (26/12) : série sans identifiant TMDb, pas de note
  if(!seule)parts.push(ni?`<span class="vu-p note ${n}">${ic(ni.i)} Ta note : <b>${esc(ni.l)}</b></span>`:n==="moyen"?`<span class="vu-p note">${ic("star")} Ta note : <b>Moyen</b></span>`:`<span class="vu-p">${ic("star")} Pas encore noté</span>`);
  l.innerHTML=parts.join("")+`<span class="vu-plus" aria-hidden="true">${ic("ellipsis")}</span>`;
  l.setAttribute("aria-label",(e?e.t+". ":"")+(seule?"":ni?"Ta note : "+ni.l+". ":"Pas encore noté. ")+"Ouvrir les actions : "+(seule?"vu, non vu, reprendre":enfants()?"note":"vu, non vu, note, reprendre"));
}
function majBlocNote(){
  const b=document.getElementById("nt-bloc");if(!b)return;
  const n=niveauDuBloc(),ni=NIV.find(x=>x.k===n);
  let h=b.querySelector(":scope > .nt-etat");
  if(!h){const h4=b.querySelector(":scope > h4");h=document.createElement("div");h.className="nt-etat";if(h4)h4.after(h);else b.prepend(h)}
  h.innerHTML=ni||n==="moyen"?`<span>Ta note actuelle : <b class="${n}">${esc(ni?ni.l:"Moyen")}</b></span><small>Touche un autre choix pour la changer, ou le choix en couleur pour la retirer.</small>`
    :`<small>Pas encore noté : un toucher suffit, tu pourras changer ensuite.</small>`;
  let L=b.querySelector(":scope > .nt-liens");
  if(!L){L=document.createElement("div");L.className="nt-liens";const r=b.querySelector(":scope > .nt-rang");if(r)r.after(L);else b.appendChild(L)}
  L.innerHTML=(n?`<button type="button" data-vu="retirer-note">${ic("x")} Retirer ma note</button>`:"")+`<button type="button" data-vu="mes-notes">${ic("list-checks")} Toutes mes notes</button>`;
  majLigne();
}
async function rendreFicheVu(o){
  FI={o,d:null};
  if(!o||!o.tmdb||(o.type!=="movie"&&o.type!=="tv"))return;
  majLigne();
  if(enfants())return;
  const d=await lireEtat(o,true);
  if(!FI||FI.o!==o||!$("#fiche").open)return;
  FI.d=d;majLigne();decorerEpisodes();
  if(d&&d.attente&&d.attente.length)suivre();
}
const prevF=window.apresFiche;
window.apresFiche=o=>{if(prevF)prevF(o);rendreFicheVu(o)};
$("#fiche").addEventListener("close",()=>{FI=null;clearTimeout(SUIVI)});
/* le bloc « Ta note » de notes.js et la liste d'épisodes d'options.js sont (re)dessinés après coup : on suit leurs changements */
new MutationObserver(ms=>{
  if(!FI)return;
  let note=false,eps=false;
  for(const m of ms){
    const t=m.target;
    if(t.closest&&t.closest("#nt-bloc")&&!(t.closest(".nt-etat,.nt-liens")))note=true;
    if(m.type==="childList")for(const n of m.addedNodes){if(n.nodeType===1){if(n.id==="nt-bloc"||n.querySelector&&n.querySelector("#nt-bloc"))note=true;if(n.matches&&(n.matches(".ep,.eps,#f-options")||n.querySelector&&n.querySelector(".ep")))eps=true}}
  }
  if(note)majBlocNote();
  if(eps)decorerEpisodes();
}).observe($("#fiche"),{childList:true,subtree:true,attributes:true,attributeFilter:["aria-pressed"]});

/* ---------- épisodes : indicateur discret + menu ---------- */
function saisonCourante(){const b=document.querySelector('#f-options .saisons button[aria-pressed="true"]');return b?+b.dataset.saison:null}
function infoEp(d,s,e){const S=d&&d.saisons&&d.saisons[String(s)];return S&&S.episodes[String(e)]||null}
function anneau(p){const c=2*Math.PI*9;return `<svg class="anneau" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" stroke-opacity=".3" stroke-width="3"/><circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" stroke-width="3" stroke-dasharray="${(c*p/100).toFixed(1)} ${c.toFixed(1)}"/></svg>`}
function indicateur(x,e){
  if(!x)return null;
  if(x.attente)return {c:"attente",h:ic("hourglass"),t:`Épisode ${e} : en attente (${x.attente==="vu"?"marquer vu":x.attente==="nonvu"?"marquer non vu":"reprendre du début"})`};
  if(x.etat==="vu")return {c:"vu",h:ic("circle-check"),t:`Épisode ${e} : vu${x.vu_le?" le "+x.vu_le:""}`};
  if(x.etat==="encours")return {c:"encours",h:anneau(x.pct),t:`Épisode ${e} : en cours, ${x.pct} %`};
  return {c:"nonvu",h:ic("circle"),t:`Épisode ${e} : pas encore vu`};
}
function decorerEpisodes(){
  if(!FI||enfants()||FI.o.type!=="tv")return;
  const d=FI.d,s=saisonCourante();
  const bloc=document.querySelector("#f-options .bloc.eps");if(!bloc||s==null)return;
  let sz=bloc.querySelector(".vu-saison");
  if(d&&d.connu){
    const S=d.saisons&&d.saisons[String(s)],p=d.serie&&d.serie.prochain;
    if(!sz){sz=document.createElement("div");sz.className="vu-saison";const ref=bloc.querySelector(".saisons");if(ref)ref.after(sz);else bloc.prepend(sz)}
    /* pwa-suite-20261224 : un seul compteur pour la saison, sur le même total que l'onglet : les épisodes chez toi (médiathèque) ;
       avant : « Saison 1 · 9/9 » (chez toi) au-dessus de « Saison 1 : 2/10 vus » (bibliothèque de la télé) */
    const O=window.optFiche&&window.optFiche(),SO=O&&O.d&&(O.d.saisons||[]).find(x=>+x.n===+s);
    const chez=SO&&SO.fichiers||0,tot=chez||(S&&S.total)||0,nv=S?Math.min(S.vus,tot||S.vus):0,partiel=SO&&SO.episodes&&chez&&chez<SO.episodes;
    const pct=tot?Math.round(100*nv/tot):0;
    sz.innerHTML=`<div class="vu-txt">${S?`<b>${nv} épisode${nv>1?"s":""} vu${nv>1?"s":""} sur ${tot}</b>${partiel?` · ${chez} sur ${SO.episodes} chez toi`:""}`:`Saison ${s} : pas dans la bibliothèque de la télé`}${p&&+p.s===+s?` · Reprendre à l'épisode ${+p.e}`:""}${S?`<div class="vu-barre"><i style="width:${pct}%"></i></div>`:""}</div>
      <button type="button" data-vu="saison" aria-label="Actions de la saison ${s} : tout marquer vu ou non vu, toute la série" title="Saison : tout marquer vu / non vu">${ic("ellipsis")}</button>`;
  }else if(sz)sz.remove();
  let at=bloc.querySelector(".vu-attente");
  const A=(d&&d.attente)||[];
  if(A.length){
    if(!at){at=document.createElement("div");at.className="vu-attente";(sz||bloc.querySelector(".saisons")||bloc.firstChild).after(at)}
    const x=A[A.length-1];
    at.innerHTML=`${ic("hourglass")}<span>${esc(x.libelle)}. ${esc(x.message||"En attente de la télé")}</span><button type="button" data-vu="annuler" data-id="${+x.id}">Annuler</button>`;
  }else if(at)at.remove();
  if(!d||!d.connu)return;
  bloc.querySelectorAll(".ep[data-ep]").forEach(r=>{
    const e=+r.dataset.ep,x=infoEp(d,s,e),I=indicateur(x,e);
    const no=r.querySelector(".no");if(!no)return;
    let b=no.querySelector(".vu-ind");
    if(!I){if(b)b.remove();return}
    if(!b){b=document.createElement("span");b.className="vu-ind";b.setAttribute("role","button");b.tabIndex=0;b.dataset.vu="ep";no.appendChild(b)}
    b.className="vu-ind "+I.c;b.innerHTML=I.h;b.setAttribute("aria-label",I.t+". Toucher pour marquer vu ou non vu");b.title=I.t;
  });
}

/* ---------- actions vu (mise en file ; la station applique quand la box est libre) ---------- */
let SUIVI=null,SUIVI_N=0;
function suivre(){
  clearTimeout(SUIVI);SUIVI_N=0;
  const tour=async()=>{
    if(!FI||!$("#fiche").open)return;
    const d=await lireEtat(FI.o,true);if(!FI)return;
    const avant=(FI.d&&FI.d.attente||[]).length;
    FI.d=d;majLigne();decorerEpisodes();
    if(d&&avant&&!(d.attente||[]).length){const f=(d.terminees||[]).slice(-1)[0];if(f)msg(f.message||"Fait sur la télé.",f.etat==="echec"?"err":"ok")}
    if(d&&(d.attente||[]).length){SUIVI_N++;SUIVI=setTimeout(tour,SUIVI_N<12?2500:15000)}
  };
  SUIVI=setTimeout(tour,1500);
}
async function marquer(o,portee,action,s,e,texte){
  const r=await post("/w/vus/marquer",{type:o.type,tmdb:+o.tmdb,portee,action,saison:s,episode:e,titre:o.titre||""});
  if(!r.ok){msg(r.message||"Refusé.","err");return}
  annulable(texte+" · envoyé à la télé dès qu'elle est libre.",async()=>{
    const a=await post("/w/vus/annuler",{id:r.id});
    msg(a.message||"Fait.",a.ok?"ok":"err");
    if(FI&&+FI.o.tmdb===+o.tmdb){FI.d=await lireEtat(o,true);majLigne();decorerEpisodes();suivre()}
    rafraichirReprendre();
  });
  if(FI&&+FI.o.tmdb===+o.tmdb&&FI.o.type===o.type){FI.d=await lireEtat(o,true);majLigne();decorerEpisodes();suivre()}
  rafraichirReprendre();
}
function rafraichirReprendre(){setTimeout(()=>{if(typeof chargerReprendre==="function")chargerReprendre()},6000)}

function menuEpisode(s,e,extra){
  if(!FI)return;
  const o=FI.o,d=FI.d,x=infoEp(d,s,e)||{etat:"nonvu"},tag=`S${ee(s)}E${ee(e)}`;
  const items=[];
  if(extra&&extra.length)items.push(...extra,{titre:"Vu sur la télé"});   // design-20261222 : un seul menu « … » (actions de l'épisode, puis vu / non vu)
  if(x.etat!=="vu"||x.attente==="nonvu")items.push({ic:"circle-check",l:"Marquer vu",sous:x.etat==="encours"?"efface aussi le point de reprise":"",fn:()=>marquer(o,"episode","vu",s,e,`${tag} marqué vu`)});
  if(x.etat!=="nonvu"||x.attente==="vu")items.push({ic:"eye-off",l:"Marquer non vu",fn:()=>marquer(o,"episode","nonvu",s,e,`${tag} marqué non vu`)});
  if(x.etat==="encours")items.push({ic:"rotate-ccw",l:"Reprendre du début",sous:`efface le point de reprise (${x.pct} %)`,fn:()=>marquer(o,"episode","debut",s,e,`${tag} : reprise effacée`)});
  items.push({sep:1},{ic:"list-checks",l:`Marquer vus jusqu'à ${tag}`,sous:"cet épisode et les précédents de la saison",confirmer:`Marquer vus les épisodes 1 à ${e} de la saison ${s} ?`,
    menage:d&&d.menage,fn:()=>marquerJusqua(o,s,e)});
  const S=d&&d.saisons&&d.saisons[String(s)];
  feuille(`${o.titre||""} · ${tag}`,`${esc(x.titre||"")}${x.titre?" · ":""}${x.etat==="vu"?"vu"+(x.vu_le?" le "+esc(x.vu_le):""):x.etat==="encours"?"en cours ("+x.pct+" %)":"pas encore vu"}${S?` · saison ${s} : ${S.vus}/${S.total} vus`:""}`,items);
}
async function marquerJusqua(o,s,e){
  /* plusieurs actions « épisode » : la station les applique dans l'ordre ; un seul « Annuler » pour le lot */
  const d=FI&&FI.d,S=d&&d.saisons&&d.saisons[String(s)];
  const ids=[];
  for(let i=1;i<=e;i++){const x=S&&S.episodes[String(i)];if(x&&x.etat==="vu")continue;
    const r=await post("/w/vus/marquer",{type:o.type,tmdb:+o.tmdb,portee:"episode",action:"vu",saison:s,episode:i,titre:o.titre||""});if(r.ok)ids.push(r.id)}
  if(!ids.length){msg("Déjà vus jusque-là.");return}
  annulable(`S${ee(s)}E01 à E${ee(e)} : marqués vus · envoyé à la télé dès qu'elle est libre.`,async()=>{
    for(const i of ids)await post("/w/vus/annuler",{id:i});
    msg("Annulé.","ok");if(FI){FI.d=await lireEtat(o,true);majLigne();decorerEpisodes();suivre()}
  });
  if(FI){FI.d=await lireEtat(o,true);majLigne();decorerEpisodes();suivre()}
}
function menuTitre(){
  if(!FI)return;
  const o=FI.o,d=FI.d,items=[];
  const n=niveauDuBloc();
  if(!(window.sansTmdb&&window.sansTmdb(o))){
  items.push({titre:"Ta note"},{html:`<div class="vf-notes" role="group" aria-label="Ta note">${NIV.map(x=>`<button type="button" data-vn="${x.k}" aria-pressed="${n===x.k}">${ic(x.i)}<span>${esc(x.l)}</span></button>`).join("")}</div>`});
  if(n)items.push({ic:"x",l:"Retirer ma note",fn:()=>noteDepuisFeuille(o,"aucune",n)});
  items.push({ic:"list-checks",l:"Toutes mes notes",sous:"changer ou retirer une note, par niveau",fn:()=>ouvrirMesNotes()});}
  if(!enfants()&&d&&d.connu){
    items.push({titre:"Vu sur la télé"});
    if(o.type==="movie"){const f=d.film||{};
      if(f.etat!=="vu")items.push({ic:"circle-check",l:"Marquer vu",sous:f.etat==="encours"?"efface aussi le point de reprise":"",fn:()=>marquer(o,"film","vu",null,null,"Marqué vu")});
      if(f.etat!=="nonvu")items.push({ic:"eye-off",l:"Marquer non vu",fn:()=>marquer(o,"film","nonvu",null,null,"Marqué non vu")});
      if(f.etat==="encours")items.push({ic:"rotate-ccw",l:"Reprendre du début",sous:`efface le point de reprise (${f.pct} %) ; le film sort de « Reprendre »`,fn:()=>marquer(o,"film","debut",null,null,"Point de reprise effacé")});
    }else{
      const s=saisonCourante()||((d.serie&&d.serie.prochain)||{}).s||1,S=d.saisons&&d.saisons[String(s)],p=d.serie&&d.serie.prochain;
      if(p&&p.entame)items.push({ic:"rotate-ccw",l:`Reprendre S${ee(p.s)}E${ee(p.e)} du début`,sous:`efface le point de reprise (${p.pct} %)`,fn:()=>marquer(o,"episode","debut",p.s,p.e,`S${ee(p.s)}E${ee(p.e)} : reprise effacée`)});
      if(S)items.push(
        {ic:"list-checks",l:`Saison ${s} : tout marquer vu`,sous:`${S.total-S.vus} épisode${S.total-S.vus>1?"s":""} à marquer`,confirmer:`Marquer les ${S.total} épisodes de la saison ${s} comme vus ?`,menage:d.menage,fn:()=>marquer(o,"saison","vu",s,null,`Saison ${s} marquée vue`)},
        {ic:"list-x",l:`Saison ${s} : tout marquer non vu`,confirmer:`Marquer les ${S.total} épisodes de la saison ${s} comme non vus ?<br><small>Les points de reprise de la saison sont aussi effacés.</small>`,ok:"Marquer non vus",fn:()=>marquer(o,"saison","nonvu",s,null,`Saison ${s} marquée non vue`)});
      const T=d.serie||{};
      if(T.total)items.push(
        {ic:"list-checks",l:"Toute la série : marquer vue",sous:`${T.total} épisodes (bonus non compris)`,confirmer:`Marquer les ${T.total} épisodes de « ${esc(o.titre||"cette série")} » comme vus ?`,menage:d.menage,fn:()=>marquer(o,"serie","vu",null,null,"Série marquée vue")},
        {ic:"list-x",l:"Toute la série : marquer non vue",confirmer:`Marquer toute la série « ${esc(o.titre||"")} » comme non vue ?<br><small>${T.vus} épisode${T.vus>1?"s":""} vu${T.vus>1?"s":""} aujourd'hui ; les points de reprise sont aussi effacés.</small>`,ok:"Marquer non vue",fn:()=>marquer(o,"serie","nonvu",null,null,"Série marquée non vue")});
      items.push({html:`<p style="margin:4px 12px 8px;color:var(--dim);font-size:12px">Un épisode : touche le rond devant son numéro, ou appui long sur la ligne.</p>`});
    }
  }else if(!enfants()&&d&&d.message)items.push({html:`<p style="margin:4px 12px 8px;color:var(--dim);font-size:14px">${esc(d.message)}</p>`});
  if(!enfants()&&!(window.sansTmdb&&window.sansTmdb(o))){
    items.push({titre:"Accueil"});
    if(window.goutsOuvrir)items.push({ic:"eye-off",l:"Pas pour moi",sous:"ce titre, un genre ou une personne ; rien n'est supprimé",fn:()=>window.goutsOuvrir(o)});
    items.push({ic:"eye-off",l:"Retirer de « Reprendre »",sous:"sur cette page seulement ; revient s'il est relu",fn:()=>masquer(o,"reprendre")});
  }
  const sous=(()=>{const e=enfants()?null:etatTxt(d,o);return e?esc(e.t):""})();
  const F=feuille(o.titre||"Ce titre",sous,items);
  F._note=(niv,btn)=>{const cur=niveauDuBloc();noteDepuisFeuille(o,niv===cur?"aucune":niv,cur);F.close()};
}
async function noteDepuisFeuille(o,niveau,avant){
  const r=await poserNote(o,niveau);
  if(!r.ok){msg(r.message||"Échec","err");return}
  annulable(texteNote(niveau,""),async()=>{const x=await poserNote(o,avant||"aucune");msg(x.ok?"Annulé : note d'avant remise.":(x.message||"Échec"),x.ok?"ok":"err");rafraichirNotes(o)});
  rafraichirNotes(o);
}
async function masquer(o,ou,retirer){
  const r=await post("/w/vus/masquer",{type:o.type,tmdb:+o.tmdb,ou,titre:o.titre||"",retirer:!!retirer});
  if(!r.ok){msg(r.message||"Échec","err");return}
  await chargerMasques();
  if(!retirer)annulable(r.message,async()=>{await post("/w/vus/masquer",{type:o.type,tmdb:+o.tmdb,ou,retirer:true});await chargerMasques();msg("Remis.","ok")});
  else msg(r.message,"ok");
}

/* clics, clavier et appui long */
let avaler=false;
document.addEventListener("click",e=>{
  if(avaler){avaler=false;e.preventDefault();e.stopPropagation();return}
  const t=e.target.closest("[data-vu]");
  if(t){
    const a=t.dataset.vu;
    if(a==="ep"){e.preventDefault();e.stopPropagation();const r=t.closest(".ep");if(r)menuEpisode(saisonCourante(),+r.dataset.ep);return}
    if(a==="saison"){menuTitre();return}
    if(a==="annuler"){post("/w/vus/annuler",{id:+t.dataset.id}).then(async r=>{msg(r.message||"Fait.",r.ok?"ok":"err");if(FI){FI.d=await lireEtat(FI.o,true);majLigne();decorerEpisodes();if(r.id)suivre()}});return}
    if(a==="mes-notes"){ouvrirMesNotes();return}
    if(a==="retirer-note"){if(FI){const cur=niveauDuBloc();noteDepuisFeuille(FI.o,"aucune",cur)}return}
    return;
  }
  if(e.target.closest("#vu-ligne")){menuTitre();return}
},true);
document.addEventListener("keydown",e=>{const t=e.target.closest&&e.target.closest(".vu-ind");if(t&&(e.key==="Enter"||e.key===" ")){e.preventDefault();t.click()}});
let lp=null;
document.addEventListener("pointerdown",()=>{avaler=false},true);   /* nouveau geste : le clic qui suit un appui long n'est plus avalé */
function appuiLong(sel,fn){
  document.addEventListener("pointerdown",e=>{
    const el=e.target.closest(sel);if(!el||e.button>0)return;
    const x0=e.clientX,y0=e.clientY;
    clearTimeout(lp&&lp.t);
    lp={el,x0,y0,t:setTimeout(()=>{el.classList.add("vu-long");setTimeout(()=>el.classList.remove("vu-long"),300);avaler=true;setTimeout(()=>avaler=false,800);
      if(navigator.vibrate)try{navigator.vibrate(12)}catch(_){}fn(el)},550)};
  },{passive:true});
  document.addEventListener("contextmenu",e=>{const el=e.target.closest(sel);if(!el)return;e.preventDefault();fn(el)});
}
const finLp=e=>{if(lp&&(e.type!=="pointermove"||Math.hypot(e.clientX-lp.x0,e.clientY-lp.y0)>10)){clearTimeout(lp.t);lp=null}};
["pointerup","pointercancel","pointermove","scroll"].forEach(t=>document.addEventListener(t,finLp,{passive:true,capture:true}));
appuiLong("#fiche .ep[data-ep]",el=>{if(!enfants()&&FI&&FI.d&&FI.d.connu)menuEpisode(saisonCourante(),+el.dataset.ep)});
appuiLong("#l-reprendre .ac-c",el=>{   /* lot Accueil : tuiles en paysage (accueil.js) */
  const b=el,o=b&&CARTES.get(b.dataset.k);if(!o||enfants())return;
  const m=/S(\d+) · É(\d+)/.exec(o.sous||""),prochain=!!o.suite;
  const items=[{ic:"eye-off",l:"Retirer de « Reprendre »",sous:"sur cette page seulement ; revient s'il est relu",fn:()=>masquer(o,"reprendre")}];
  if(o.type==="movie")items.push({ic:"rotate-ccw",l:"Reprendre du début",sous:"efface le point de reprise sur la télé",fn:()=>marquer(o,"film","debut",null,null,"Point de reprise effacé")},
    {ic:"circle-check",l:"Marquer vu",fn:()=>marquer(o,"film","vu",null,null,"Marqué vu")});
  else if(m&&!prochain)items.push({ic:"rotate-ccw",l:`Reprendre S${ee(+m[1])}E${ee(+m[2])} du début`,fn:()=>marquer(o,"episode","debut",+m[1],+m[2],`S${ee(+m[1])}E${ee(+m[2])} : reprise effacée`)},
    {ic:"circle-check",l:`Marquer S${ee(+m[1])}E${ee(+m[2])} vu`,fn:()=>marquer(o,"episode","vu",+m[1],+m[2],`S${ee(+m[1])}E${ee(+m[2])} marqué vu`)});
  items.push({ic:"info",l:"Ouvrir la fiche",fn:()=>ouvrirFiche(o)});
  feuille(o.titre||"",esc(o.sous||""),items);
});
document.querySelectorAll("#l-reprendre").forEach(x=>x.classList.add("vu-tuile-long"));

/* ---------- Reprendre : titres retirés (masques de la page) ---------- */
let MASQ={items:[],suggestions:[]};
async function chargerMasques(){
  try{MASQ=await j(`/w/vus/masques?profil=${profil}`)}catch(e){return}
  if(typeof chargerReprendre==="function")chargerReprendre();   /* recharge et refiltre « Reprendre » */
  if(MN&&MN.open)rendreMasques();
}
const dateLoc=q=>{const d=new Date(q*1000),z=n=>String(n).padStart(2,"0");return `${d.getFullYear()}-${z(d.getMonth()+1)}-${z(d.getDate())} ${z(d.getHours())}:${z(d.getMinutes())}:${z(d.getSeconds())}`};
/* « Retirer de Reprendre » : filtre appliqué juste avant le rendu de la rangée ; le titre revient s'il est relu après le retrait (lastplayed plus récent) */
if(typeof rendreReprendre==="function"){
  const orig=rendreReprendre;
  rendreReprendre=function(){
    try{const M=(MASQ.items||[]).filter(x=>x.ou==="reprendre");
      if(M.length&&REP&&Array.isArray(REP.items))REP.items=REP.items.filter(o=>!M.some(x=>x.type===o.type&&+x.tmdb===+o.tmdb&&String(o.quand||"")<=dateLoc(x.quand)))}catch(e){}
    return orig.apply(this,arguments);
  };
}

/* ---------- vue « Mes notes » ---------- */
let MN=null,MNDATA=[],MNF={niv:"tout",tri:"recent",q:""};
function creerMN(){
  if(MN)return MN;
  MN=document.createElement("dialog");MN.id="mes-notes";MN.tabIndex=-1;MN.setAttribute("aria-labelledby","mn-titre");
  MN.innerHTML=`<div class="mn-tete"><h2 id="mn-titre">${ic("star")} Mes notes <span class="n" id="mn-n"></span><button type="button" class="mn-fermer" data-mn="fermer" aria-label="Fermer">${ic("x")}</button></h2>
    <p class="mn-sous" id="mn-sous">Un toucher change la note ; toucher le choix en couleur la retire. « Annuler » quelques secondes après.</p>
    <div class="mn-f" role="group" aria-label="Filtrer par note" id="mn-f"></div>
    <div class="mn-outils"><input type="search" id="mn-q" placeholder="Chercher un titre noté" aria-label="Chercher un titre noté" autocomplete="off">
    <select id="mn-tri" aria-label="Trier"><option value="recent">Plus récentes</option><option value="titre">Titre A-Z</option><option value="note">Par note</option></select></div></div>
    <div class="mn-corps" id="mn-corps"><p class="mn-vide">Chargement…</p></div>`;
  document.body.appendChild(MN);
  MN.addEventListener("click",async e=>{
    if(e.target.closest('[data-mn="fermer"]')){MN.close();return}
    const f=e.target.closest("[data-mnf]");if(f){MNF.niv=f.dataset.mnf;rendreMN();return}
    const v=e.target.closest(".mn-ligne [data-vn]");
    if(v){const L=v.closest(".mn-ligne"),o=MNDATA[+L.dataset.i];const avant=o.niveau||"aucune",niv=v.dataset.vn===o.niveau?"aucune":v.dataset.vn;
      v.disabled=true;const r=await poserNote(o,niv);v.disabled=false;
      if(!r.ok){msg(r.message||"Échec","err");return}
      o.niveau=niv==="aucune"?"":niv;o.libelle=LIBN[o.niveau]||"";majLigneMN(L,o);
      annulable(texteNote(niv,o.titre),async()=>{const x=await poserNote(o,avant);if(x.ok){o.niveau=avant==="aucune"?"":avant;o.libelle=LIBN[o.niveau]||"";const L2=MN.querySelector(`.mn-ligne[data-i="${L.dataset.i}"]`);if(L2)majLigneMN(L2,o);msg("Annulé : note d'avant remise.","ok")}else msg(x.message||"Échec","err");
        if(window.chargerANoter)window.chargerANoter()});
      if(window.chargerANoter)window.chargerANoter();
      return}
    const fi=e.target.closest(".mn-ligne [data-mnfiche]");
    if(fi){const o=MNDATA[+fi.closest(".mn-ligne").dataset.i];MN.close();ouvrirFiche({type:o.type,tmdb:o.tmdb,titre:o.titre,annee:o.annee,poster:o.poster,_m:"mesnotes"});return}
    const rm=e.target.closest("[data-remettre]");
    if(rm){const [t,m]=rm.dataset.remettre.split(":");rm.disabled=true;await masquer({type:t,tmdb:+m},rm.dataset.ou,true);return}
  });
  MN.querySelector("#mn-q").addEventListener("input",e=>{MNF.q=e.target.value;rendreMN()});
  MN.querySelector("#mn-tri").addEventListener("change",e=>{MNF.tri=e.target.value;rendreMN()});
  MN.addEventListener("close",()=>{const remettre=()=>{if(location.hash==="#mes-notes")history.replaceState(null,"","#"+(typeof vueCour!=="undefined"?vueCour:"accueil"))};
    /* pwa-qualite-20261223 : fermée par la croix ou Échap, la pile des couches revient d'abord en arrière (history.back) ; l'ancre est remise
       APRÈS ce retour, sinon l'entrée restait et un « retour » rouvrait Mes notes */
    if(history.state&&history.state.dCouche){addEventListener("popstate",function f(){removeEventListener("popstate",f);setTimeout(remettre,0)})}else remettre()});
  return MN;
}
const normT=s=>String(s||"").normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase();
function ligneMN(o,i){
  const img=urlOk(o.poster)?`<img class="aff" data-mnfiche src="${esc(o.poster)}" alt="" loading="lazy">`:`<button type="button" class="aff" data-mnfiche aria-label="Fiche de ${esc(o.titre)}"><span>${esc(o.titre)}</span></button>`;
  return `<article class="mn-ligne" data-i="${i}">${img}<div><button type="button" class="t" data-mnfiche>${esc(o.titre)}${o.annee?` <span>(${+o.annee})</span>`:""}</button>
    <div class="q"></div><div class="nt-rang" role="group" aria-label="Note de ${esc(o.titre)}">${NIV.map(x=>`<button type="button" data-vn="${x.k}" aria-pressed="false" aria-label="${esc(x.l)}">${ic(x.i)}<span class="nt-l">${esc(x.l)}</span></button>`).join("")}</div></div></article>`;
}
function majLigneMN(L,o){
  L.classList.toggle("retiree",!o.niveau);
  L.querySelector(".q").innerHTML=`${o.type==="tv"?"Série":"Film"} · ${o.niveau?`<b class="${o.niveau}">${esc(LIBN[o.niveau]||o.libelle)}</b>`:"<b>note retirée</b>"}${o.jour?` · notée le ${esc(o.jour)}`:""}`;
  L.querySelectorAll("[data-vn]").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.vn===o.niveau)));
}
function rendreMN(){
  if(!MN)return;
  const cpt={tout:MNDATA.length,adore:0,aime:0,moyen:0,aime_pas:0};MNDATA.forEach(o=>{if(cpt[o.niveau]!=null)cpt[o.niveau]++});
  const F=[["tout","Toutes",""],["adore","J'adore","heart"],["aime","J'aime","thumbs-up"],["moyen","Moyen","star"],["aime_pas","Je n'aime pas","thumbs-down"]].filter(x=>x[0]==="tout"||cpt[x[0]]||MNF.niv===x[0]);
  MN.querySelector("#mn-f").innerHTML=F.map(([k,l,i])=>`<button type="button" class="puce" data-mnf="${k}" aria-pressed="${MNF.niv===k}">${i?ic(i):""}${esc(l)} <span>${cpt[k]||0}</span></button>`).join("");
  MN.querySelector("#mn-n").textContent=MNDATA.length?String(MNDATA.length):"";
  const q=normT(MNF.q.trim());
  let L=MNDATA.map((o,i)=>[o,i]).filter(([o])=>(MNF.niv==="tout"||o.niveau===MNF.niv||o._garde)&&(!q||normT(o.titre).includes(q)));
  const rang={adore:0,aime:1,moyen:2,aime_pas:3,"":4};
  if(MNF.tri==="titre")L.sort((a,b)=>normT(a[0].titre).localeCompare(normT(b[0].titre)));
  else if(MNF.tri==="note")L.sort((a,b)=>rang[a[0].niveau]-rang[b[0].niveau]||b[0].quand-a[0].quand);
  else L.sort((a,b)=>b[0].quand-a[0].quand);
  const c=MN.querySelector("#mn-corps");
  c.innerHTML=(L.length?L.map(([o,i])=>ligneMN(o,i)).join(""):`<p class="mn-vide">${MNDATA.length?"Aucune note pour ce filtre.":"Aucune note pour l'instant : note un titre depuis sa fiche ou la rangée « À noter »."}</p>`)+`<div class="mn-masques" id="mn-masques"></div>`;
  c.querySelectorAll(".mn-ligne").forEach(x=>majLigneMN(x,MNDATA[+x.dataset.i]));
  rendreMasques();
}
function rendreMasques(){
  const z=MN&&MN.querySelector("#mn-masques");if(!z)return;
  const S=MASQ.suggestions||[],R=(MASQ.items||[]).filter(x=>x.ou==="reprendre");
  const l=(x,ou)=>`<div class="mn-m"><span>${esc(x.titre||"Titre "+x.tmdb)} <small style="color:var(--dim)">(${x.type==="tv"?"série":"film"})</small></span><button type="button" data-remettre="${esc(x.type)}:${+x.tmdb}" data-ou="${ou}">Remettre</button></div>`;
  z.innerHTML=(S.length?`<h3>Ne plus proposer (${S.length})</h3>${S.map(x=>l(x,"suggestions")).join("")}`:"")+(R.length?`<h3>Retirés de « Reprendre » (${R.length})</h3>${R.map(x=>l(x,"reprendre")).join("")}`:"");
}
async function chargerMesNotes(){
  let d;try{d=await j(`/w/vus/notes?profil=${profil}`)}catch(e){MN.querySelector("#mn-corps").innerHTML=`<p class="mn-vide">Indisponible pour l'instant.</p>`;return}
  MNDATA=d.items||[];
  MN.querySelector("#mn-sous").textContent=(enfants()?"Notes du profil Enfants. ":"")+"Un toucher change la note ; toucher le choix en couleur la retire. « Annuler » quelques secondes après.";
  rendreMN();
}
function ouvrirMesNotes(niv){
  creerMN();if(niv)MNF.niv=niv;
  if(FEUILLE&&FEUILLE.open)FEUILLE.close();
  if(!MN.open){MN.showModal();if(!window.navClavier)MN.focus({preventScroll:true})}
  if(location.hash!=="#mes-notes")history.replaceState(null,"","#mes-notes");
  chargerMesNotes();chargerMasques();
}
window.ouvrirMesNotes=ouvrirMesNotes;
/* pour la refonte (design-20261222, menu « … » des épisodes) : ouvrir les actions vu d'un épisode ou du titre depuis un autre menu */
window.vusMenuEpisode=(s,e,extra)=>{if(!enfants()&&FI&&FI.d&&FI.d.connu){menuEpisode(+s,+e,extra);return true}return false};   // design-20261222 : actions en plus, vrai si le menu est ouvert
window.vusMenuTitre=()=>menuTitre();   // design-20261222 D9 : clic droit sur une affiche
window.addEventListener("hashchange",()=>{if(location.hash==="#mes-notes")ouvrirMesNotes()});
if(location.hash==="#mes-notes")setTimeout(ouvrirMesNotes,300);

/* entrées : menu « Plus » (téléphone), page Gardés, onglet Bilan */
{const mp=document.getElementById("menu-plus");
 if(mp&&!mp.querySelector("[data-vu-mn]")){
   const a=document.createElement("a");a.href="#mes-notes";a.dataset.vuMn="1";
   a.innerHTML=`${ic("star")}<span>Mes notes<small>Changer ou retirer une note</small></span>`;
   const g=mp.querySelector('a[data-mv="gardes"]');if(g)g.after(a);else mp.appendChild(a);
   a.addEventListener("click",e=>{e.preventDefault();
     /* pwa-qualite-20261223 : « Plus » se ferme d'abord (la pile retire son entrée d'historique), Mes notes s'ouvre ensuite ; avant, Mes notes
        changeait l'adresse trop tôt, l'entrée de « Plus » restait et il fallait deux « retour » après avoir fermé Mes notes */
     let fait=false;const ouvrir=()=>{if(fait)return;fait=true;removeEventListener("popstate",apres);ouvrirMesNotes()};
     const apres=()=>setTimeout(ouvrir,0);
     if(history.state&&history.state.dCouche){addEventListener("popstate",apres);setTimeout(ouvrir,800)}
     mp.hidden=true;const bp=document.getElementById("onglet-plus");if(bp)bp.setAttribute("aria-expanded","false");
     if(!(history.state&&history.state.dCouche))ouvrir()});
 }}
function lienVues(){
  const g=document.getElementById("vue-gardes");
  if(g){const h=[...g.querySelectorAll("section h2")].find(x=>/dernières notes/i.test(x.textContent));
    if(h&&!h.parentNode.querySelector("[data-vu-gn]")){const b=document.createElement("div");b.className="nt-liens";b.dataset.vuGn="1";
      b.innerHTML=`<button type="button" data-vu="mes-notes">${ic("list-checks")} Toutes mes notes : changer ou retirer</button>`;const s=h.parentNode.querySelector(".sous");(s||h).after(b)}}
  const bi=document.getElementById("vue-bilan");
  if(bi&&!bi.querySelector("[data-vu-bn]")&&bi.firstElementChild){const b=document.createElement("div");b.className="nt-liens";b.dataset.vuBn="1";b.style.margin="0 0 6px";
    b.innerHTML=`<button type="button" data-vu="mes-notes">${ic("star")} Mes notes : changer ou retirer une note</button>`;bi.prepend(b)}
}
new MutationObserver(lienVues).observe(document.querySelector("main")||document.body,{childList:true,subtree:true});
lienVues();
chargerMasques();
document.querySelectorAll(".profils button").forEach(b=>b.addEventListener("click",()=>setTimeout(()=>{ST.clear();chargerMasques()},500)));
})();
