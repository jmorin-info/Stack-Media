/* v1.0.2, chantier qualité (02/01/2027) : complète « Tes versions » (versions_ici.js) avec la clé « possedees » de /w/versions-ici : ligne repliée
   « Ce qui change », pastilles « Conseillée », « Ton choix », « À conserver », doublon signalé, regroupement par édition. Second paquet : rien ici
   n'est nécessaire à l'ouverture. Le choix manuel passe toujours avant (la pastille « Utilisée » de versions_ici.js n'est jamais touchée) ; rien
   n'est supprimé ni remplacé ; profil Enfants : rien. Textes par textContent. */
(function(){
const $=(s,r)=>(r||document).querySelector(s);
const enf=()=>{try{return typeof enfants==="function"?enfants():document.body.classList.contains("enfants")}catch(e){return false}};
const el=(t,c,x)=>{const n=document.createElement(t);if(c)n.className=c;if(x!=null)n.textContent=x;return n};
document.head.insertAdjacentHTML("beforeend",`<style id="v102v-style">
#vi-bloc .v102-chg{margin:0 0 12px;font-size:14px;line-height:1.45;color:var(--t2)}
#vi-bloc .v102-chg summary{min-height:44px;display:flex;align-items:center;cursor:pointer;color:var(--t1);font-weight:600}
#vi-bloc .v102-chg ul{margin:0 0 4px;padding:0 0 0 18px}
#vi-bloc .v102-raison{margin:0 0 12px;font-size:14px;line-height:1.45;color:var(--t2)}
#vi-bloc .v102-ed{list-style:none;grid-column:1/-1;margin:8px 0 0;font-size:14px;font-weight:600;color:var(--t2)}
#vi-bloc .v102-doublon{margin:0;padding:2px 16px 8px 18px;font-size:14px;line-height:1.4;color:var(--t2)}
</style>`);
const ED={imax:"IMAX",longue:"Version longue",cinema:"Version cinéma",autre:"Autre montage"};
const ORDRE=["imax","longue","cinema","autre"];
/* [pur] -> {pastilles{id:[texte]}, doublons{id:phrase}, familles[[clé,[ids]]], change[], raison} d'après possedees ; vide sans rien à montrer */
function plan(P){
  const r={pastilles:{},doublons:{},familles:[],change:[],raison:""};
  if(!P||typeof P!=="object")return r;
  const g=P.groupes||{},m=P.meilleure||{},add=(i,t)=>{(r.pastilles[i]=r.pastilles[i]||[]).push(t)};
  if(m.id)add(m.id,m.manuel?"Ton choix":"Conseillée");
  if(m.ouvert&&Array.isArray(m.alternatives))m.alternatives.forEach(i=>add(i,"À toi de choisir"));
  Object.entries(g.fiches||{}).forEach(([i,f])=>{if(f&&f.a_conserver)add(i,"À conserver")});
  (g.doublons||[]).forEach(d=>{if(d&&Array.isArray(d.ids))d.ids.forEach(i=>{r.doublons[i]=String(d.phrase||"")})});
  const E=g.editions||{},fam=ORDRE.map(k=>[k,(E[k]||[]).filter(Boolean)]).filter(x=>x[1].length);
  if(fam.length>1)r.familles=fam;
  const c=P.comparaison||{};
  r.change=(Array.isArray(c.change)?c.change:[]).concat(Array.isArray(c.non_mesure)?c.non_mesure:[]).filter(x=>typeof x==="string"&&x);
  r.raison=typeof m.raison==="string"?m.raison:"";
  return r;
}
window.qualitePagePlan=plan;   /* essais */
function decorer(){
  const b=$("#vi-bloc"),V=window.versionsIci,D=V&&V.etat&&V.etat();
  if(!b||!D||!D.ok||D.type!=="movie"||enf())return;
  const P=D.possedees;if(!P)return;
  const sig=(b.dataset.h||"").length+":"+JSON.stringify(P).length+":"+(D.lue||"");
  if(b.dataset.v102===sig&&$(".v102-chg,.v102-raison,[data-v102]",b))return;
  const p=plan(P),ul=$(".vi-liste",b);if(!ul)return;
  const act=b.contains(document.activeElement)?document.activeElement:null;
  b.querySelectorAll("[data-v102]").forEach(x=>x.remove());
  const li=id=>[...ul.children].find(x=>x.matches(".vi-v")&&x.querySelector("[data-vi]")&&x.querySelector("[data-vi]").dataset.vi===id);
  Object.entries(p.pastilles).forEach(([i,T])=>{const c=li(i),t=c&&$(".vi-t",c);if(t)T.forEach(x=>{const s=el("small",null,x);s.dataset.v102="1";t.appendChild(s)})});
  Object.entries(p.doublons).forEach(([i,ph])=>{const c=li(i);if(c&&ph){const q=el("p","v102-doublon",ph);q.dataset.v102="1";const a=$(".vi-acts",c);a?c.insertBefore(q,a):c.appendChild(q)}});
  if(p.familles.length){
    p.familles.forEach(([k,ids])=>{const h=el("li","v102-ed",ED[k]);h.dataset.v102="1";ul.appendChild(h);ids.forEach(i=>{const c=li(i);if(c)ul.appendChild(c)})});
  }
  const nt=$(".vi-note",b);
  if(nt){
    if(p.raison){const q=el("p","v102-raison",p.raison);q.dataset.v102="1";nt.after(q)}
    if(p.change.length){const d=el("details","v102-chg");d.dataset.v102="1";d.appendChild(el("summary",null,"Ce qui change"));const u=el("ul");p.change.forEach(x=>u.appendChild(el("li",null,x)));d.appendChild(u);(p.raison?$(".v102-raison",b):nt).after(d)}
  }
  b.dataset.v102=sig;
  if(act&&b.contains(act)===false&&act.dataset){const a=[...act.attributes].find(x=>x.name.startsWith("data-vi"));const z=a&&$(`[${a.name}="${a.value}"]`,b);if(z)z.focus({preventScroll:true})}
}
let T=0;
const fc=$("#f-corps");if(fc)new MutationObserver(()=>{clearTimeout(T);T=setTimeout(()=>{try{decorer()}catch(e){}},120)}).observe(fc,{childList:true,subtree:true});
try{decorer()}catch(e){}
})();
