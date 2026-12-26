/* ce_soir.js (pwa-suite-20261224, lot Ce soir ; maquette plan/maquettes-interface-20261225/ce-soir.html) :
   1. « Ce soir » : une ligne sous la une ; deux questions d'un toucher (temps, qui regarde), trois titres CHEZ TOI avec leur raison, « Trois autres »
      (GET /w/ce-soir, lu à l'ouverture ; choix gardés sur l'appareil). Un toucher ouvre la fiche par-dessus ; « retour » revient aux idées ;
   2. fiche : un nom de l'équipe ouvre la recherche de la page sur ce nom ; rayon « Du même réalisateur » (GET /w/meme-realisateur), chez toi seulement,
      sans les films déjà dans « Dans la même saga ».
   Lecture seule : rien n'est demandé, rien n'est lancé d'ici. */
(function(){
const $=(s,r=document)=>r.querySelector(s);
const E=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const F=s=>E(s).replace(/ ([:;!?»])/g,"\u00a0$1").replace(/« /g,"«\u00a0");
const I=n=>`<svg class="ic" aria-hidden="true"><use href="#i-${n}"/></svg>`;
const T=x=>typeof x==="string"?x:"",L_=x=>Array.isArray(x)?x.filter(y=>y&&typeof y==="object"):[];
const U=u=>/^(https:\/\/|\/w\/img\/)/.test(T(u))?u:"";
const enf=()=>typeof profil!=="undefined"&&profil==="enfants";
const lire=async u=>{try{const r=await fetch(u,{credentials:"same-origin"});const d=r.ok?await r.json():null;return d&&typeof d==="object"?d:null}catch(e){return null}};
const st=document.createElement("style");st.id="ce-soir-style";st.textContent=`
#s-cesoir{margin:12px 0 0}
#s-cesoir button{display:flex;align-items:center;gap:12px;width:100%;min-height:56px;padding:8px 16px;border:0;border-radius:var(--r,12px);background:var(--s1);color:var(--t1);font:inherit;text-align:left;cursor:pointer}
#s-cesoir .ic{flex:none;width:22px;height:22px;color:var(--t2)}#s-cesoir .cs-l{flex:1;min-width:0;font-weight:600}
#s-cesoir small{display:block;margin-top:2px;font-size:14px;font-weight:400;color:var(--t2)}
#s-cesoir button:focus-visible{outline:2px solid var(--laiton)}
@media(min-width:900px){#s-cesoir{max-width:560px}dialog#cs-feuille{max-width:1040px}}
#cs-feuille h4{margin:16px 0 8px;font-size:14px;font-weight:600;color:var(--t2)}.cs-q>div:first-child h4{margin-top:0!important}
.cs-c{display:flex;flex-wrap:wrap;gap:8px}.cs-c .puce{padding:0 14px}
.cs-n{margin:8px 0 0;font-size:14px;line-height:1.4;color:var(--t2)}
.cs-p{display:grid;gap:4px;margin:20px 0 0;padding:0;list-style:none}
.cs-t{display:flex;align-items:center;gap:16px;width:100%;min-height:44px;padding:8px 0;border:0;background:none;color:var(--t1);font:inherit;text-align:left;cursor:pointer;border-radius:var(--r-s,6px)}
.cs-t:hover:not(:disabled){background:none}.cs-t:focus-visible{outline:2px solid var(--laiton);outline-offset:2px}
.cs-i{position:relative;flex:none;display:block;width:80px;aspect-ratio:2/3;border-radius:var(--r-s,6px);overflow:hidden;background:var(--s2)}
.cs-i img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;display:block}
.cs-i:not(:has(img))::before{content:attr(data-t);position:absolute;inset:0;padding:8px;font-size:12px;line-height:1.3;color:var(--t2)}
.cs-x{display:grid;gap:4px;min-width:0}.cs-x>span{font-size:14px;line-height:1.4;color:var(--t2);display:-webkit-box;-webkit-line-clamp:5;-webkit-box-orient:vertical;overflow:hidden}
.cs-x b{font-size:16px;font-weight:600;line-height:1.25}.cs-x small{font-size:14px;color:var(--t2);font-variant-numeric:tabular-nums}
.cs-p>li:first-child .cs-x>span{color:var(--laiton)}
.cs-e{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin:12px 0 0;color:var(--t2);font-size:14px}.cs-e .puce{display:inline-flex;align-items:center;gap:8px}.cs-e .puce .ic{width:18px;height:18px}
.cs-v{padding:32px 0 16px;text-align:center;color:var(--t2)}.cs-v b{display:block;margin-bottom:4px;font-size:16px;color:var(--t1)}.cs-v .puce{margin-top:16px}
.cs-sq{height:120px;border-radius:var(--r-s,6px);background:var(--s2)}
@media(min-width:900px){.cs-p{grid-template-columns:repeat(3,minmax(0,1fr));gap:24px;align-items:start}.cs-q{display:flex;gap:48px}.cs-q h4{margin-top:0!important}
 .cs-t{align-items:flex-start}.cs-i{width:104px}.cs-sq{height:156px}.cs-t:hover b{text-decoration:underline;text-underline-offset:3px}}
@media(prefers-reduced-motion:no-preference){.cs-p.neuf>li{animation:cs-vient .24s ease both}.cs-p.neuf>li:nth-child(2){animation-delay:40ms}.cs-p.neuf>li:nth-child(3){animation-delay:80ms}@keyframes cs-vient{from{opacity:0;transform:translateY(8px)}}}
/* équipe : la puce entière est le bouton, le rôle est posé dessus */
.casting>span:has(>.pers){display:grid;padding:0;overflow:hidden}
.casting .pers{grid-area:1/1;min-height:52px;padding:7px 12px 25px;border:0;border-radius:10px;background:none;color:inherit;font:inherit;font-weight:600;text-align:left;cursor:pointer}
.casting>span>.pers:only-child{padding-bottom:7px}
.casting .pers+small{grid-area:1/1;align-self:end;padding:0 12px 7px;pointer-events:none}
.casting .pers:hover:not(:disabled){background:var(--s3)}.casting .pers:focus-visible{outline:2px solid var(--laiton);outline-offset:-2px}
#mr-bloc{margin:24px 0 8px;min-width:0}#mr-bloc h3{margin:0;font-size:16px;font-weight:600;line-height:1.3;color:var(--t1)}#mr-bloc>p{margin:2px 0 4px;font-size:14px;line-height:1.4;color:var(--t2)}
#mr-bloc .ac-rail{margin-inline:-16px;padding-inline:16px;gap:12px}#mr-bloc .ac-rail>li{width:112px}
`;document.head.appendChild(st);

/* ---------- 1. Ce soir ---------- */
const vA=$("#vue-accueil"),env=$("#ac-envie");
let D=null,GR="",DU="",TOUR=0,GV="";
window.ceSoirOuvrir=g=>{GV=T(g);return ouvrir()};   /* lot À voir ensemble : ouvre « Ce soir » sur un groupe */
const cleC=()=>"ce-soir:"+(typeof profil==="undefined"?"":profil);
if(vA){const s=document.createElement("section");s.id="s-cesoir";s.setAttribute("aria-label","Ce soir");
  s.innerHTML=`<button type="button" aria-haspopup="dialog">${I("moon")}<span class="cs-l">Que regarder ce soir\u00a0?<small>Trois idées parmi tes titres</small></span>${I("chevron-right")}</button>`;
  if(env)env.after(s);else vA.prepend(s);   /* vitrine.js : un élément inconnu suit son voisin du dessus */
  s.firstChild.addEventListener("click",()=>{GV="";ouvrir()})}
const groupe=()=>L_(D&&D.groupes).find(g=>g.id===GR);
const liste=(d=DU)=>{const g=groupe();return L_(g&&g.titres&&g.titres[d])};
async function ouvrir(){
  const f=window.designFeuille("cs-feuille","Ce soir"),c=$(".d-feuille-c",f);
  c.innerHTML=`<p class="md-sr">Chargement…</p><div class="cs-p">${'<span class="cs-sq"></span>'.repeat(3)}</div>`;c.onclick=toucher;
  if(!f.open)f.showModal();
  const p=typeof profil==="undefined"?"parent":profil;
  D=await lire("/w/ce-soir?profil="+encodeURIComponent(p));TOUR=0;
  if(!f.open)return;
  const G=L_(D&&D.groupes);
  if(!G.length||!L_(D.creneaux).length){c.innerHTML=`<div class="cs-v"><b>${D?"Pas d'idées prêtes pour l'instant":"Pas lisible pour l'instant"}</b>${D?"Elles sont préparées deux fois par jour. Reviens un peu plus tard.":"Réessaie dans un moment."}</div>`;return}
  let m={};try{m=JSON.parse(localStorage.getItem(cleC())||"{}")||{}}catch(e){}
  GR=G.some(g=>g.id===GV)?GV:G.some(g=>g.id===m.g)?m.g:T(D.defaut)||G[0].id;
  DU=D.creneaux.some(x=>x.id===m.d)?m.d:D.creneaux.some(x=>x.id==="deux_heures")?"deux_heures":D.creneaux[0].id;
  const pc=(a,x)=>`<button type="button" class="puce" data-cs-${a}="${E(x.id)}">${E(T(x.libelle))}</button>`;
  c.innerHTML=`<div class="cs-q"><div><h4 id="cs-ht">Combien de temps\u00a0?</h4><div class="cs-c" role="group" aria-labelledby="cs-ht">${L_(D.creneaux).map(x=>pc("d",x)).join("")}</div></div>
    ${G.length>1?`<div><h4 id="cs-hq">Qui regarde\u00a0?</h4><div class="cs-c" role="group" aria-labelledby="cs-hq">${G.map(x=>pc("g",x)).join("")}</div></div>`:""}</div><p class="cs-n" id="cs-n"></p><p class="md-sr" id="cs-dit" aria-live="polite"></p><div id="cs-prop"></div>`;
  rendre()}
function rendre(){
  const c=$("#cs-feuille"),z=$("#cs-prop");if(!z)return;
  c.querySelectorAll("[data-cs-d]").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.csD===DU)));
  c.querySelectorAll("[data-cs-g]").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.csG===GR)));
  const g=groupe(),n=$("#cs-n"),L=liste();n.textContent=T(g&&g.confiance);n.hidden=!n.textContent;
  if(!L.length){const a=L_(D.creneaux).find(x=>liste(x.id).length);
    z.innerHTML=`<div class="cs-v"><b>Rien qui tienne dans ce temps</b>Aucune idée chez toi pour ce choix.${a?`<br><button type="button" class="puce" data-cs-d="${E(a.id)}">Essayer « ${E(a.libelle)} »</button>`:""}</div>`;$("#cs-dit").textContent="Rien qui tienne dans ce temps.";return}
  if(TOUR*3>=L.length)TOUR=0;
  const d=Math.max(0,Math.min(TOUR*3,L.length-3)),V=L.slice(d,d+3);   /* la dernière page est complète : toujours trois titres quand il y en a trois */
  z.innerHTML=`<ol class="cs-p neuf">${V.map((x,i)=>{const po=U(x.poster);
    return `<li><button type="button" class="cs-t" data-cs-o="${d+i}"><span class="cs-i" data-t="${E(T(x.titre))}">${po?`<img src="${E(po)}" alt="" width="104" height="156" decoding="async">`:""}</span><span class="cs-x"><span>${F(T(x.raison))}</span><b>${F(T(x.titre))}</b><small>${F(T(x.ligne))}</small></span></button></li>`}).join("")}</ol>
    <div class="cs-e">${L.length>3?`<button type="button" class="puce" data-cs-autres>${I("rotate-cw")}${(TOUR+1)*3>=L.length?"Revoir les premiers":"Trois autres"}</button>`:""}<span>Tous chez toi.</span></div>`;
  $("#cs-dit").textContent=V.map(x=>T(x.titre)).join(", ")}
function toucher(e){
  const o=e.target.closest("[data-cs-o]");
  if(o){const x=liste()[+o.dataset.csO];if(x&&typeof window.ouvrirFiche==="function")window.ouvrirFiche({type:x.type==="tv"?"tv":"movie",tmdb:+x.tmdb,titre:T(x.titre),annee:x.annee||null,poster:U(x.poster),raison:T(x.raison),sous:T(x.ligne),suite:!!T(x.episode),_m:"ce-soir"});return}
  if(e.target.closest("[data-cs-autres]")){TOUR++;rendre();const b=$("#cs-prop [data-cs-autres]");if(b)b.focus({preventScroll:true});return}
  const d=e.target.closest("[data-cs-d]"),g=e.target.closest("[data-cs-g]");if(!d&&!g)return;
  if(d)DU=d.dataset.csD;else GR=g.dataset.csG;
  TOUR=0;try{localStorage.setItem(cleC(),JSON.stringify({g:GR,d:DU}))}catch(x){}
  rendre();if(!document.activeElement||document.activeElement===document.body){const b=$(`#cs-feuille [data-cs-d="${DU}"]`);if(b)b.focus({preventScroll:true})}}

/* ---------- 2. Fiche : équipe et même réalisateur ---------- */
document.addEventListener("click",e=>{
  const b=e.target.closest("[data-pers]");if(!b||!window.designRecherche)return;
  const q=$("#q");if(!q)return;
  [...document.querySelectorAll("dialog[open]")].reverse().forEach(d=>d.close());
  window.designRecherche.ouvrir();q.value=b.dataset.pers;window._immediat=true;q.dispatchEvent(new Event("input"));window._immediat=false;q.blur();   /* pas de clavier par-dessus les résultats */
});
const MEMO=new Map();let CLE="";
async function realisateur(){
  const O=window.optFiche&&window.optFiche(),f=$("#fiche"),o=O&&O.o;
  if(!f||!f.open||!o||!["movie","tv"].includes(o.type)||!+o.tmdb||O.d&&O.d.refuse)return;
  const k=(enf()?"e":"a")+o.type+(+o.tmdb),cle=window.ficheN+":"+k;
  if(CLE===cle)return;CLE=cle;
  let d=MEMO.get(k);
  if(!d||Date.now()-d.t>120000){const x=await lire(`/w/meme-realisateur?type=${o.type}&tmdb=${+o.tmdb}${enf()?"&profil=enfants":""}`);d={t:x?Date.now():0,x};MEMO.set(k,d);if(MEMO.size>40)MEMO.delete(MEMO.keys().next().value)}
  const L=L_(d.x&&d.x.items).filter(x=>+x.tmdb&&T(x.titre)),z=$("#f-corps .fiche-txt");
  if(CLE!==cle||!f.open||!L.length||!z)return;
  const a=$("#mr-bloc");if(a)a.remove();
  const b=document.createElement("section");b.id="mr-bloc";b.setAttribute("aria-labelledby","mr-t");
  b.innerHTML=`<h3 id="mr-t">${E(T(d.x.titre)||"Du même réalisateur")}</h3><p>${E([T(d.x.qui),L.length+(L.length>1?" titres chez toi":" titre chez toi")].filter(Boolean).join(" · "))}</p><ul class="ac-rail">${L.map(x=>`<li><button type="button" class="ac-c" data-a="fiche" data-k="${E(garder({type:x.type==="tv"?"tv":"movie",tmdb:+x.tmdb,titre:T(x.titre),annee:x.annee||null,poster:U(x.poster),_m:"realisateur"}))}"><span class="ac-i">${U(x.poster)?`<img src="${E(x.poster)}" alt="" width="200" height="300" loading="lazy" decoding="async">`:`<span class="ac-mono" aria-hidden="true">${E(T(x.titre))}</span>`}</span><span class="ac-x"><b>${F(T(x.titre))}</b>${x.annee?`<span>${+x.annee}</span>`:""}</span></button></li>`).join("")}</ul>`;
  /* sous la saga (qui peut arriver après), au-dessus de « Gérer ce titre » */
  const place=()=>{const s=$("#ms-bloc",z);if(s){if(s.nextElementSibling!==b)s.after(b);return}
    let g=$(".gerer",z);while(g&&g.parentElement!==z)g=g.parentElement;if(g)g.before(b);else z.append(b)};
  place();const mo=new MutationObserver(()=>{const s=$("#ms-bloc",z);if(s&&s.nextElementSibling!==b){mo.disconnect();s.after(b)}});mo.observe(z,{childList:true,subtree:true});setTimeout(()=>mo.disconnect(),15000);
}
{const prev=window.ficheReplisApres;window.ficheReplisApres=function(){if(prev)prev();realisateur().catch(()=>{})}}
{const f=$("#fiche");if(f)f.addEventListener("close",()=>{CLE=""})}
})();
