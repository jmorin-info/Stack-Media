/* sante_seance.js (v1.0.2, lot sante-seance) : second paquet. Trois ajouts, adultes seulement (profil Enfants : rien, aucune requête).
   1. Bilan : carte « Note de santé » (GET /w/sante/note) : note sur 100 avec ses raisons, incidents des 7 jours, changements de configuration non documentés.
      Relevé absent ou vieux : « Non mesuré ».
   2. Fiche d'un film : bouton « Préparer la séance » -> feuille (GET /w/seance/preparer, lecture seule) : liste de contrôle, heure de fin, bandes-annonces ;
      « Lancer la séance » demande une confirmation, puis POST /w/seance/lancer. Rien ne part sans cet appui.
   3. Gardés : « À garder ? » (GET /w/garder/propositions) ; « Garder sur le disque » = le geste existant POST /w/garder-local, un titre à la fois.
   Tout texte vient de données : textContent uniquement. */
"use strict";
(function(){
const enf=()=>(typeof profil!=="undefined"&&profil==="enfants")||document.body.classList.contains("enfants");
let retirer=()=>{};
const L=x=>Array.isArray(x)?x:[],T=x=>typeof x==="string"?x:"";
const prof=()=>typeof profil!=="undefined"?profil:"parent";
function el(tag,cls,txt){const e=document.createElement(tag);if(cls)e.className=cls;if(txt!=null)e.textContent=txt;return e}
async function get(u){const r=await fetch(u+(u.includes("?")?"&":"?")+"profil="+encodeURIComponent(prof()),{credentials:"same-origin"});if(!r.ok)throw 0;return r.json()}
async function post(u,c){const r=await fetch(u,{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify(Object.assign({profil:prof()},c))});return r.json()}
const quand=t=>new Date(t*1000).toLocaleString("fr-FR",{day:"numeric",month:"short",hour:"2-digit",minute:"2-digit"});
const dur=s=>s>=86400?Math.round(s/86400)+" j":s>=3600?Math.round(s/3600)+" h":Math.max(1,Math.round(s/60))+" min";
document.head.appendChild(Object.assign(el("style"),{textContent:`
.v1-c{background:var(--s1);border-radius:var(--r,16px);padding:16px;margin:0 0 12px}.v1-c h3{margin:0 0 6px;font-size:16px;font-weight:600}
.v1-n{font-size:28px;font-weight:700;font-variant-numeric:tabular-nums;color:var(--laiton)}.v1-p{margin:6px 0 0;font-size:14px;color:var(--t2);overflow-wrap:anywhere}
.v1-l{list-style:none;margin:8px 0 0;padding:0;display:grid;gap:8px;font-size:14px;color:var(--t2)}
.v1-bt{min-height:44px;display:flex;align-items:center;gap:8px;width:100%;padding:0 16px;border:0;border-radius:12px;background:var(--s2,#1A1A1D);color:var(--t1);font:inherit;cursor:pointer}
.v1-bt.pr{background:var(--laiton);color:#141416;font-weight:600}.v1-bt[disabled]{opacity:.6}
.v1-e{font-weight:600}.v1-e.ok{color:var(--ok)}.v1-e.attention,.v1-e.non{color:var(--warn)}.v1-ag{margin:0 0 16px}
`}));

/* ---------- 1. note de santé */
const S=document.createElement("section");S.id="v102-note";S.hidden=true;
let vu=0;
async function note(){
  if(enf()){retirer();return}
  const bilan=document.getElementById("vue-bilan");if(!bilan)return;const n=++vu;let d=null;
  try{d=await get("/w/sante/note")}catch(e){d=null}
  if(n!==vu)return;S.textContent="";
  const c=el("div","v1-c");c.appendChild(el("h3",null,"Note de santé"));
  const g=d&&d.note&&d.note.globale;
  if(!d||!d.pret||typeof g!=="number"){c.appendChild(el("p","v1-p",T(d&&d.message)||"Non mesuré : le relevé de santé n'est pas disponible."));}
  else{
    c.appendChild(el("div","v1-n",g+" / 100"));
    const r=L(d.note.raisons);if(r.length){c.appendChild(el("p","v1-p","Pourquoi cette note"));const u=el("ul","v1-l");r.slice(0,8).forEach(x=>u.appendChild(el("li",null,T(x))));c.appendChild(u)}
    const i=L(d.incidents);c.appendChild(el("p","v1-p",i.length?"Incidents des 7 derniers jours":"Aucun incident noté sur les 7 derniers jours."));
    if(i.length){const u=el("ul","v1-l");i.slice(0,8).forEach(x=>u.appendChild(el("li",null,T(x.titre)+" : "+(x.etat==="rouge"?"problème":"à voir")+", depuis le "+quand(x.debut)+(x.en_cours?", en cours depuis "+dur(x.duree_s):x.plus_suivi?", n'est plus suivi (ce n'est pas une guérison)":", revenu à la normale après "+dur(x.duree_s)))));c.appendChild(u)}
    const v=d.derive;if(v){c.appendChild(el("p","v1-p","Changements de configuration non documentés"));c.appendChild(el("p","v1-p",T(v.phrase)));
      if(L(v.details).length){const u=el("ul","v1-l");v.details.slice(0,6).forEach(x=>u.appendChild(el("li",null,T(x))));c.appendChild(u)}}
    else c.appendChild(el("p","v1-p","Changements de configuration : non mesuré."));
    if(d.maj)c.appendChild(el("p","v1-p","Relevé du "+quand(d.maj)));
  }
  S.appendChild(c);S.hidden=false;
}
{const b=document.getElementById("vue-bilan");if(b){const ap=document.getElementById("s-sante-m");if(ap&&ap.parentNode===b)b.insertBefore(S,ap);else b.appendChild(S);
  const o=window.chargerBilan;window.chargerBilan=function(){note();return o?o.apply(this,arguments):undefined};
  if(typeof vueCour!=="undefined"&&vueCour==="bilan")note()}}

/* ---------- 2. Préparer la séance */
function ouvrirSeance(o){
  const F=window.designFeuille;if(!F||!o||o.type!=="movie"||!o.tmdb)return;
  const f=F("v1-seance","Préparer la séance"),c=f.querySelector(".d-feuille-c")||f;c.textContent="";c.appendChild(el("p","v1-p","Je vérifie…"));if(!f.open)f.showModal();
  get("/w/seance/preparer?type=movie&tmdb="+encodeURIComponent(o.tmdb)).then(d=>{
    c.textContent="";
    if(!d||!d.ok){c.appendChild(el("p","v1-p",T(d&&d.message)||"La séance n'est pas disponible."));return}
    c.appendChild(el("p","v1-p",T(d.titre)));c.appendChild(el("p","v1-e "+(d.verdict==="pret"?"ok":"attention"),T(d.resume)));
    const u=el("ul","v1-l");L(d.lignes).forEach(x=>{const li=el("li");li.appendChild(el("span","v1-e "+T(x.etat),({ok:"Bon",attention:"À regarder",non:"Bloquant",non_mesure:"Non mesuré"})[x.etat]||""));li.appendChild(document.createTextNode(" : "+T(x.phrase)));u.appendChild(li)});c.appendChild(u);
    if(T(d.fin))c.appendChild(el("p","v1-p","Fin prévue : "+d.fin));
    const b=L(d.bandes);c.appendChild(el("p","v1-p",b.length?"Bandes-annonces choisies"+(d.bandes_repli?" (choix de la semaine)":""):"Aucune bande-annonce choisie."));
    if(b.length){const w=el("ul","v1-l");b.forEach(x=>w.appendChild(el("li",null,T(x.titre)+(x.resolution?" · "+T(x.resolution):"")+(L(x.raisons).length?" · "+x.raisons.join(", "):""))));c.appendChild(w)}
    const pl=d.plan||{};if(!d.autorise){c.appendChild(el("p","v1-p",T(pl.raison)||T(d.resume)||"Pas de séance pour l'instant."));return}
    if(pl.avertissement)c.appendChild(el("p","v1-p",T(pl.avertissement)));
    c.appendChild(el("p","v1-p","Ce qui se passera"));const e=el("ul","v1-l");L(pl.etapes).filter(x=>x.a_faire).forEach(x=>e.appendChild(el("li",null,T(x.titre)+(x.attend_le_film?" (dès que le film commence)":"")+(x.facultatif?" (si possible)":""))));c.appendChild(e);
    const go=el("button","v1-bt pr","Lancer la séance");go.type="button";c.appendChild(go);const m=el("p","v1-p");m.setAttribute("role","status");c.appendChild(m);
    go.onclick=()=>{
      if(go.dataset.sur!=="1"){go.dataset.sur="1";go.textContent="Confirmer : lancer la séance maintenant";m.textContent="Un second appui lance la séance sur la télé.";return}
      go.disabled=true;m.textContent="Lancement…";
      post("/w/seance/lancer",{type:"movie",tmdb:+o.tmdb,confirme:true}).then(r=>{m.textContent=T(r&&r.message)||"Fait.";go.hidden=true;if(r&&r.suivi==="attente")suivre(f,m)}).catch(()=>{m.textContent="Service injoignable : rien n'a été confirmé.";go.disabled=false;go.dataset.sur=""});
    };
  }).catch(()=>{c.textContent="";c.appendChild(el("p","v1-p","Non mesuré : la préparation n'a pas répondu."))});
}
/* l'extinction n'est programmée que quand le film commence : on relit l'état toutes les 20 s, jusqu'au message final (abandon compris) ; arrêt page cachée ou feuille fermée */
function suivre(f,m){
  const t=setTimeout(async()=>{
    if(document.hidden||!f.open||enf())return;
    let d=null;try{d=await get("/w/seance/suivi")}catch(e){d=null}
    if(!f.open||document.hidden)return;
    if(d&&d.message)m.textContent=T(d.message);
    if(!d||d.etat==="attente")suivre(f,m);
  },20000);
  f.addEventListener("close",()=>clearTimeout(t),{once:true});
}
window.preparerSeance=ouvrirSeance;
function bouton(){
  if(enf()){retirer();return}
  const fi=document.getElementById("fiche");if(!fi||fi.querySelector("[data-v102-seance]"))return;
  const O=window.optFiche&&window.optFiche(),o=O&&O.o;if(!o||o.type!=="movie")return;
  const lire=fi.querySelector(".tv-bt.tv-lire");if(!lire)return;
  const z=fi.querySelector(".d-pr-bt");const ou=z?z.parentNode:null;if(!ou||!ou.parentNode)return;
  const b=el("button","v1-bt","Préparer la séance");b.type="button";b.dataset.v102Seance="1";b.onclick=()=>ouvrirSeance(window.optFiche&&window.optFiche().o||o);ou.after(b);
}
{const fi=document.getElementById("fiche");if(fi&&window.MutationObserver){let t=0;new MutationObserver(()=>{if(!t)t=setTimeout(()=>{t=0;bouton()},250)}).observe(fi,{childList:true,subtree:true});t=setTimeout(()=>{t=0;bouton()},250)}}      // fiche déjà ouverte avant ce script (lien direct)

/* ---------- 3. À garder ? */
const G=document.createElement("section");G.id="v102-agarder";G.className="g-sec v1-ag";G.hidden=true;let gt=0;
retirer=()=>{S.hidden=true;G.hidden=true;gt=0;document.querySelectorAll("[data-v102-seance]").forEach(b=>b.remove());const f=document.getElementById("v1-seance");if(f&&f.open)f.close()};
async function garder(){
  if(enf()){retirer();return}
  const v=document.getElementById("vue-gardes");if(!v||v.hidden||document.hidden||Date.now()-gt<30000)return;gt=Date.now();
  let d=null;try{d=await get("/w/garder/propositions")}catch(e){d=null}
  G.textContent="";const P=d&&d.pret?L(d.propositions):[];
  if(!P.length){G.hidden=true;return}
  G.appendChild(el("h2",null,"À garder ?"));G.appendChild(el("p","v1-p","Des titres que tu regardes ou suis, encore lus à distance. Rien n'est copié sans ton appui."));
  const u=el("ul","v1-l");u.setAttribute("role","list");
  P.forEach(x=>{const li=el("li","v1-c");li.appendChild(el("h3",null,T(x.titre)+(x.saison&&!new RegExp("saison\\s*"+x.saison+"\\s*$","i").test(T(x.titre))?" · saison "+x.saison:"")));
    li.appendChild(el("p","v1-p",(x.taille_go!=null?String(x.taille_go).replace(".",",")+" Go. ":"")+T(x.pourquoi)));
    const b=el("button","v1-bt","Garder sur le disque");b.type="button";const m=el("p","v1-p");m.setAttribute("role","status");
    b.onclick=()=>{b.disabled=true;m.textContent="…";post("/w/garder-local",Object.assign({action:"garder"},x.demande)).then(r=>{m.textContent=T(r&&(r.message||r.erreur))||"Demandé.";if(!(r&&r.ok!==false&&!r.erreur))b.disabled=false}).catch(()=>{m.textContent="Service injoignable.";b.disabled=false})};
    li.appendChild(b);li.appendChild(m);u.appendChild(li)});
  G.appendChild(u);G.hidden=false;
}
{const v=document.getElementById("vue-gardes");if(v){const ou=()=>{const c=document.getElementById("g-corps");if(c&&G.nextSibling!==c&&c.parentNode)c.parentNode.insertBefore(G,c)};
  new MutationObserver(()=>{if(!v.hidden){ou();garder()}}).observe(v,{attributes:true,attributeFilter:["hidden"]});
  document.addEventListener("visibilitychange",()=>{if(!document.hidden){ou();garder()}});if(!v.hidden){ou();garder()}}}
})();
