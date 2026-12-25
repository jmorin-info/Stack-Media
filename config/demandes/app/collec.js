/* collec.js : onglet « Collections » de la page 8480 (19/12/2026, chantier collections-20261219). Chargé après le script de page.html ;
   réutilise ses fonctions (j, esc, garder, ouvrirFiche via data-a="fiche", badgesTech, montrerVue). Données : GET /w/collections et
   /w/collection (collec.py) ; le profil Enfants est filtré CÔTÉ SERVEUR. Aucune action d'écriture ici. */
"use strict";
(function(){
  const css=`
  .coll-sec .rangee .tuile .m{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .coll-rang{position:absolute;left:6px;bottom:6px;background:#000c;color:#fff;font-weight:800;font-size:12px;border-radius:8px;padding:1px 7px}
  .coll-vu{background:var(--b-ok);color:#fff}
  .coll-ordre{display:inline-flex;gap:6px;margin:0 0 10px}
  .coll-intro{color:var(--dim);font-size:14px;margin:4px 0 12px}
  .coll-retour{margin:0 0 10px}`;   /* lot 6 (22/12) : la réduction des libellés de la barre du bas (7 onglets) est retirée : 5 onglets sur téléphone */
  const st=document.createElement("style");st.textContent=css;document.head.appendChild(st);

  /* onglet et vue */
  const nav=document.querySelector("nav.vues"),apres=nav&&nav.querySelector('a[data-v="ma-liste"]');
  if(!nav||!apres)return;
  const lien=document.createElement("a");lien.href="#collections";lien.dataset.v="collections";
  lien.innerHTML=ic("layout-grid")+"Collections";
  apres.after(lien);
  const vue=document.createElement("div");vue.className="vue";vue.id="vue-collections";vue.hidden=true;
  vue.innerHTML=`<section><h2>Collections<span class="n" id="c-coll"></span></h2>
    <p class="coll-intro" id="coll-intro">Rangées calculées automatiquement à partir de ta médiathèque : réalisateurs, sagas dans l'ordre, vitrines image et son, films primés, jamais vus, pour ce soir, ambiances…</p>
    <div class="filtres coll-groupes" role="group" aria-label="Familles de collections" id="coll-groupes"></div></section>
    <div id="coll-liste"><p class="vide">Chargement…</p></div>`;
  document.querySelector("main").appendChild(vue);

  let DONNEES=null,GROUPE="tout",DETAIL=null,ORDRE="sortie",charge=false;
  const MINI=m=>m?(m>=60?Math.floor(m/60)+" h "+String(m%60).padStart(2,"0"):m+" min"):"";

  function tuileC(o,coll){
    const k=garder(Object.assign({},o,{_m:"coll-"+coll.id}));
    const img=urlOk(o.poster)?`<img src="${esc(o.poster)}" alt="" loading="lazy">`:`<span class="sansimg">${esc(o.titre)}</span>`;
    const haut=(o.vu?`<span class="bd coll-vu">Vu</span>`:"")+(o.prix_annee?`<span class="bd tech">${coll.id==="palme"?"Palme":"Oscar"} ${+o.prix_annee}</span>`:"");
    const rang=(coll.groupe==="sagas"||coll.groupe==="a-finir")?`<span class="coll-rang" aria-hidden="true">${+o.rang}</span>`:"";
    const sous=[MINI(+o.duree_min)].filter(Boolean).join(" · ");
    return `<article class="tuile" data-n="${esc(norm(o.titre+" "+(o.titre_orig||"")))}"><button class="vis" data-a="fiche" data-k="${k}" aria-label="${esc(o.titre)} : détails">${img}
      <span class="haut-g">${haut}</span><span class="bas-g">${badgesTech(o.badges)}</span>${rang}</button>
      <div class="txt"><h3 class="t">${esc(o.titre)}${o.annee?` <span class="m">(${+o.annee})</span>`:""}</h3><div class="m">${esc(sous)}${o.note?(sous?" · ":"")+ic("star","l")+" "+(+o.note).toFixed(1):""}</div></div>
      <div class="act"><button class="ba icone" data-a="ba" data-k="${k}" aria-label="Bande-annonce de ${esc(o.titre)}" title="Bande-annonce">${ic("play")}</button><button data-a="fiche" data-k="${k}">Détails</button></div></article>`;
  }
  function section(c){
    return `<section class="coll-sec"><h2>${esc(c.titre)}<span class="n">${+c.n}</span>${c.n>c.items.length||c.a_ordre_histoire?`<button type="button" class="plus" data-coll="${esc(c.id)}">Tout voir</button>`:""}</h2>
      <p class="sous">${esc(c.sous)}</p><div class="rangee">${c.items.map(o=>tuileC(o,c)).join("")}</div></section>`;
  }
  function rendre(){
    const L=$("#coll-liste");
    if(!DONNEES){L.innerHTML=`<p class="vide">Chargement…</p>`;return}
    if(!DONNEES.pret){L.innerHTML=`<p class="vide">${esc(DONNEES.message||"Collections pas encore calculées.")}</p>`;return}
    const cs=DONNEES.collections||[];
    const grp=[...new Set(cs.map(c=>c.groupe))];
    $("#coll-groupes").innerHTML=[`<button type="button" class="puce" data-cg="tout" aria-pressed="${GROUPE==="tout"}">Tout</button>`].concat(grp.map(g=>`<button type="button" class="puce" data-cg="${esc(g)}" aria-pressed="${GROUPE===g}">${esc((DONNEES.groupes||{})[g]||g)}</button>`)).join("");
    $("#c-coll").textContent=" "+cs.length;
    const vis=GROUPE==="tout"?cs:cs.filter(c=>c.groupe===GROUPE);
    L.innerHTML=vis.length?vis.map(section).join("")+`<p class="detail">${esc(DONNEES.source||"")}${typeof DONNEES.maj==="number"&&DONNEES.maj>0?" Mis à jour le "+new Date(DONNEES.maj*1000).toLocaleString("fr-FR",{day:"numeric",month:"short",hour:"2-digit",minute:"2-digit"})+".":""}</p>`
      :`<p class="vide">Aucune collection ici${profil==="enfants"?" pour le profil Enfants":""}.</p>`;
  }
  /* lot Cohérence (2.3) : « 60 sur 1 078 » et « Suite » : le nombre annoncé et ce qui est ouvert sont dits */
  const nb=n=>(+n).toLocaleString("fr-FR");
  const piedC=c=>{const vu=(+c.depuis||0)+c.items.length,t=+c.possibles||vu;return t>60?`<div class="coll-pied" style="grid-column:1/-1;display:flex;align-items:center;justify-content:space-between;gap:12px;margin:16px 0 0"><span class="detail" role="status">${nb(vu)} sur ${nb(t)}</span>${vu<t?`<button type="button" class="puce" data-csuite="${vu}" style="min-height:44px">Suite</button>`:""}</div>`:""};
  async function suite(b){
    b.disabled=true;const id=DETAIL,ord=ORDRE;let r;try{r=await j(`/w/collection?id=${encodeURIComponent(id)}&ordre=${ord}&depuis=${+b.dataset.csuite}&profil=${profil}`)}catch(e){r=null}
    if(DETAIL!==id||ORDRE!==ord||!b.isConnected)return;
    const c=r&&(r.collections||[])[0];if(!c||!c.items.length){b.disabled=false;b.textContent="Réessayer";return}
    const g=$("#coll-liste .grille"),p=b.closest(".coll-pied"),n=g.childElementCount;g.insertAdjacentHTML("beforeend",c.items.map(o=>tuileC(o,c)).join(""));p.outerHTML=piedC(c);
    const f=g.children[n]&&g.children[n].querySelector("button,a");if(f)f.focus({preventScroll:true});
  }
  async function detail(id,ordre){
    DETAIL=id;ORDRE=ordre||"sortie";
    const L=$("#coll-liste");L.innerHTML=`<div class="grille">${sq(6)}</div>`;
    let r;try{r=await j(`/w/collection?id=${encodeURIComponent(id)}&ordre=${ORDRE}&profil=${profil}`)}catch(e){L.innerHTML=`<p class="vide">Collection indisponible.</p>`;return}
    const c=(r.collections||[])[0];if(!c){L.innerHTML=`<p class="vide">Collection indisponible.</p>`;return}
    const ordreBt=c.a_ordre_histoire?`<div class="coll-ordre" role="group" aria-label="Ordre"><button type="button" class="puce" data-cordre="sortie" aria-pressed="${c.ordre==="sortie"}">Ordre de sortie</button><button type="button" class="puce" data-cordre="histoire" aria-pressed="${c.ordre==="histoire"}">Ordre de l'histoire</button></div>`:"";
    L.innerHTML=`<section class="coll-sec" data-saga="${esc(id)}"><button type="button" class="puce coll-retour" data-cretour>${ic("arrow-left")} Toutes les collections</button><h2>${esc(c.titre)}<span class="n">${+c.n}</span></h2><p class="sous">${esc(c.sous)}${c.ordre==="histoire"?" · dans l'ordre chronologique de l'histoire":""}</p>${ordreBt}
      <div class="grille">${c.items.map(o=>tuileC(o,c)).join("")}</div>${piedC(c)}</section>`;
    window.scrollTo({top:0});
    if(window.dejaVuBouton)window.dejaVuBouton(id);
  }
  async function charger(force){
    if(charge&&!force){rendre();return}
    try{DONNEES=await j("/w/collections?profil="+profil);charge=true}catch(e){DONNEES={pret:false,message:"Collections indisponibles pour l'instant."}}
    DETAIL=null;rendre();
  }
  document.addEventListener("click",e=>{
    const g=e.target.closest("[data-cg]");if(g){GROUPE=g.dataset.cg;DETAIL=null;rendre();window.scrollTo({top:0});return}
    const p=e.target.closest("[data-coll]");if(p){detail(p.dataset.coll);return}
    const o=e.target.closest("[data-cordre]");if(o&&DETAIL){detail(DETAIL,o.dataset.cordre);return}
    const su=e.target.closest("[data-csuite]");if(su&&DETAIL){suite(su);return}
    if(e.target.closest("[data-cretour]")){DETAIL=null;rendre();window.scrollTo({top:0})}
  });

  /* intégration aux vues de la page (montrerVue est une fonction globale de page.html) */
  const origine=window.montrerVue;
  window.montrerVue=function(v,depuisHash){
    if(v!=="collections")return origine(v,depuisHash);
    vueCour="collections";document.body.dataset.vue="collections";
    document.querySelectorAll(".vue").forEach(el=>el.hidden=el.id!=="vue-collections");
    document.querySelectorAll("nav.vues a").forEach(a=>{if(a.dataset.v==="collections")a.setAttribute("aria-current","page");else a.removeAttribute("aria-current")});
    stock.set("vue","collections");charger();
  };
  lien.addEventListener("click",e=>{e.preventDefault();if(vueCour==="collections"){if(DETAIL){DETAIL=null;rendre()}window.scrollTo({top:0,behavior:"smooth"});return}
    history.replaceState(null,"","#collections");window.montrerVue("collections");window.scrollTo({top:0})});
  /* changement de profil : la page bascule la classe « enfants » du body */
  let enf=document.body.classList.contains("enfants");
  new MutationObserver(()=>{const n=document.body.classList.contains("enfants");if(n===enf)return;enf=n;charge=false;if(vueCour==="collections")charger(true)}).observe(document.body,{attributes:true,attributeFilter:["class"]});
  /* pwa-suite-20261224 (lot 1) : ouverture d'une collection depuis le rayon de la Médiathèque (navigation.js) */
  window.collecOuvrir=function(id){
    history.replaceState(null,"","#collections");vueCour="collections";document.body.dataset.vue="collections";
    document.querySelectorAll(".vue").forEach(el=>el.hidden=el.id!=="vue-collections");stock.set("vue","collections");
    Promise.resolve(charge?null:charger()).then(()=>detail(id));
  };
  if((location.hash||"")==="#collections")window.montrerVue("collections");
})();
