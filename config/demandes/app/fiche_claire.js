/* vague 4 (27/12/2026, demande de jmorin) : « Ton fichier » : une fiche claire du film ou de l'épisode PRÉSENT chez toi.
   Cinq lignes en mots simples : Image (4K, HDR10, Dolby Vision et son profil), Son (Atmos, TrueHD, DTS-HD, DD+, canaux), Langues audio,
   Sous-titres français (forcés / complets, présents ou absents), Taille ; une note courte quand la station sait ce qu'en font la TV et la barre.
   Seulement ce que la station a MESURÉ (GET /w/fiche-claire, fiche_claire.py, lecture seule) ; sinon « Non vérifié ». D'où ça vient : derrière (i).
   Film : sous le titre, à la place de la ligne « Version chez toi » (masquée par le style, rien n'est retiré). Épisode : dans son détail
   (« … » › « Détails de l'épisode » ou toucher son titre), à la place de la petite fiche technique (masquée par le style).
   Rien ne cherche, ne compare ni ne propose de version. Une seule écriture par fiche ; au repos, aucune. Profil Enfants : rien. */
(function(){
const $=(s,r)=>(r||document).querySelector(s);
const esc=s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const enf=()=>{try{return typeof enfants==="function"?enfants():document.body.classList.contains("enfants")}catch(e){return false}};
const MEMO={};
document.head.insertAdjacentHTML("beforeend",`<style id="fc-style">
.fc-bloc{margin:12px 0 0;max-width:560px}
.fc-bloc>h4{display:flex;align-items:center;gap:4px;margin:0 0 4px;font-size:14px;font-weight:600;color:var(--t2);letter-spacing:0}
.fc-bloc>h4>.d-aide{margin:-12px -10px -12px -4px}
.fc-l{display:grid;grid-template-columns:auto 1fr;gap:4px 12px;margin:0;font-size:14px;line-height:1.4}
.fc-l>div{display:contents}
.fc-l dt{color:var(--t2);white-space:nowrap}
.fc-l dd{margin:0;color:var(--t1);overflow-wrap:anywhere}
.fc-l dd.fc-nv{color:var(--t2)}
.fc-l dd small{display:block;font-size:14px;color:var(--t2);margin-top:1px}
.fc-bloc .d-bulle{margin-top:8px}
.fc-l details{margin-top:2px}.fc-l summary{min-height:44px;display:flex;align-items:center;cursor:pointer;color:var(--t2);font-size:14px}
.fc-l details ul{margin:0 0 6px;padding:0 0 0 18px;font-size:14px;line-height:1.4;color:var(--t2)}
#f-corps .fiche-in:has(.fc-bloc) .d-version{display:none!important}
.ep-det .fc-bloc{margin:8px 0 10px}
.ep-det:has(.fc-bloc) .se-ep,.ep-det:has(.fc-bloc) .ep-aud,.ep-det:has(.fc-bloc) b.st-alerte{display:none!important}
</style>`);

/* [pur] réponse de /w/fiche-claire -> HTML du bloc, ou "" (rien à montrer) */
function blocHTML(d){
  if(!d||d.ok!==true||d.present!==true||!Array.isArray(d.lignes))return "";
  const L=d.lignes.filter(l=>l&&typeof l==="object"&&l.terme&&l.valeur);
  if(!L.length||!L.some(l=>l.verifie))return "";
  return `<dl class="fc-l">${L.map(l=>`<div><dt>${esc(l.terme)}</dt><dd${l.verifie?"":' class="fc-nv"'}>${esc(l.valeur)}${l.note?`<small>${esc(l.note)}</small>`:""}${Array.isArray(l.raisons)&&l.raisons.length?`<details><summary>Voir les raisons</summary><ul>${l.raisons.map(r=>`<li>${esc(r)}</li>`).join("")}</ul></details>`:""}</dd></div>`).join("")}</dl>`;
}
window.ficheClaireHTML=blocHTML;   /* essais */

function lire(url){
  const r=MEMO[url];if(r&&Date.now()-r.t<120000)return r.p;
  const x={t:Date.now(),p:fetch(url,{credentials:"same-origin"}).then(y=>y.ok?y.json():null).catch(()=>null)};
  MEMO[url]=x;x.p.then(d=>{if(!d&&MEMO[url]===x)delete MEMO[url]});return x.p;
}
function construire(cle,d){
  const h=blocHTML(d);if(!h)return null;
  const s=document.createElement("section");s.className="fc-bloc";s.dataset.fc=cle;s.setAttribute("aria-label","Ton fichier");
  s.innerHTML=`<h4>Ton fichier</h4>${h}`;
  const dl=s.querySelector(".fc-l");
  if(d.source&&window.designAide){const A=window.designAide(dl,esc(d.source),"D'où viennent ces informations");if(A){s.querySelector("h4").appendChild(A.bouton);dl.after(A.bulle)}}
  return s;
}

/* ---------- film ---------- */
/* 31/12 (choix du propriétaire) : style Verre, téléphone et tablette : « Ton fichier » vient juste APRÈS le résumé (information secondaire). Classique et
   ordinateur : place inchangée, sous le titre. */
const blocFilm=()=>$("#f-corps .fiche-in .fc-bloc,#f-corps>.fiche-txt>.fc-bloc");
const finResume=()=>{if(document.documentElement.dataset.style!=="verre"||!matchMedia("(max-width:899px)").matches)return null;
  return $("#f-corps>.fiche-txt>.d-plus-txt")||$("#f-corps>.fiche-txt>.f-resume")};
async function film(){
  if(enf())return;
  const t=$("#fiche[open] #f-titre"),b=$("#f-corps .bloc[data-hc-type='movie'][data-hc-tmdb]");if(!t||!b)return;
  const tm=+b.dataset.hcTmdb;if(!(tm>0))return;
  const cle="movie:"+tm,fi=t.closest(".fiche-in");if(!fi)return;
  const ex=blocFilm();if(ex&&ex.dataset.fc===cle)return;
  const d=await lire("/w/fiche-claire?type=movie&tmdb="+tm);
  const t2=$("#fiche[open] #f-titre"),fi2=t2&&t2.closest(".fiche-in"),b2=$("#f-corps .bloc[data-hc-type='movie'][data-hc-tmdb]");
  if(!fi2||!b2||+b2.dataset.hcTmdb!==tm||enf())return;
  const ex2=blocFilm();if(ex2&&ex2.dataset.fc===cle)return;
  const s=construire(cle,d);if(!s)return;
  if(ex2)ex2.remove();
  const col=t2.parentNode,ap=finResume()||col.querySelector(":scope>.d-version")||col.querySelector(":scope>#f-edlang")||[...col.querySelectorAll(":scope>.meta")].pop();
  if(ap)ap.after(s);else col.appendChild(s);
}
{const fc=$("#f-corps");if(fc)new MutationObserver(()=>{clearTimeout(film.t);film.t=setTimeout(()=>film().catch(()=>{}),250)}).observe(fc,{childList:true,subtree:true})}

/* ---------- épisode : à l'ouverture de son détail ---------- */
async function episode(e){
  if(enf())return;
  const O=window.optFiche&&window.optFiche();if(!O||!O.o||O.o.type!=="tv"||!O.d||O.d.refuse)return;
  const tm=+O.o.tmdb,sa=+O.d.saison,ep=(O.d.episodes||[]).find(x=>x.e===e);
  const p=document.getElementById("det-"+e);if(!p||p.hidden||!ep||!ep.fichier||!(tm>0))return;
  const cle=`tv:${tm}:${sa}:${e}`;if(p.querySelector(`.fc-bloc[data-fc="${cle}"]`))return;
  const d=await lire(`/w/fiche-claire?type=tv&tmdb=${tm}&s=${sa}&e=${e}`);
  const O2=window.optFiche&&window.optFiche();if(!O2||!O2.o||+O2.o.tmdb!==tm||!O2.d||+O2.d.saison!==sa||!p.isConnected||enf())return;
  if(p.querySelector(`.fc-bloc[data-fc="${cle}"]`))return;
  const s=construire(cle,d);if(!s)return;
  const av=[...p.children].find(x=>x.matches(".se-ep,.vx-entree,.tel"));if(av)av.before(s);else p.appendChild(s);
}
document.addEventListener("click",ev=>{const d=ev.target.closest&&ev.target.closest("[data-detail]");if(d)setTimeout(()=>episode(+d.dataset.detail).catch(()=>{}),0)});
/* 28/12 (session-moonlight) : arrive avec le second paquet : fiche (et détail d'épisode) déjà ouverts à son arrivée servis tout de suite (rien sinon) */
film().catch(()=>{});document.querySelectorAll('#fiche[open] [id^="det-"]:not([hidden])').forEach(p=>{const e=+p.id.slice(4);if(e>0)episode(e).catch(()=>{})});
})();
