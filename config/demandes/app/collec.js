/* collec.js : onglet « Collections » de la page 8480 (19/12/2026, chantier collections-20261219). Chargé après le script de page.html ;
   réutilise ses fonctions (j, esc, garder, ouvrirFiche via data-a="fiche", badgesTech, montrerVue). Données : GET /w/collections et
   /w/collection (collec.py) ; le profil Enfants est filtré CÔTÉ SERVEUR. Aucune action d'écriture ici.
   lot Ce soir (26/12) : 12 rayons montés, la suite au défilement (modèle suite() de navigation.js) ; une collection ouverte a son entrée
   d'historique (#collections/<id>) : « retour » revient à la liste, au même endroit, puis à l'écran d'où l'on venait. */
"use strict";
(function(){
  const css=`
  .coll-sec .rangee .tuile .m{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .coll-rang{position:absolute;left:6px;bottom:6px;background:#000c;color:#fff;font-weight:800;font-size:12px;border-radius:8px;padding:1px 7px}
  html body .coll-sec .bd.coll-vu{display:inline-flex;align-items:center;gap:4px;padding:3px 6px;border-radius:4px;background:rgba(0,0,0,.72);color:#F2EEE6;font-size:12px;font-weight:600;line-height:1.25}.coll-vu .ic{width:12px;height:12px;margin:0}
  #coll-plus{display:flex;margin:20px auto 0;min-height:44px}#coll-plus[hidden]{display:none}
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
    <div id="coll-liste"><p class="vide">Chargement…</p></div><div id="coll-fin" aria-hidden="true"></div><button type="button" class="bt petit" id="coll-plus" hidden>Afficher plus</button>`;
  document.querySelector("main").appendChild(vue);

  let DONNEES=null,GROUPE="tout",DETAIL=null,ORDRE="sortie",charge=false;
  const PAS=12;let VIS=[],N=0,GARDE=null;   /* rayons à montrer, rayons montés, liste mise de côté pendant qu'une collection est ouverte */
  const MINI=m=>m?(m>=60?Math.floor(m/60)+" h "+String(m%60).padStart(2,"0"):m+" min"):"";

  function tuileC(o,coll){
    const k=garder(Object.assign({},o,{_m:"coll-"+coll.id}));
    const img=urlOk(o.poster)?`<img src="${esc(o.poster)}" alt="" loading="lazy">`:`<span class="sansimg">${esc(o.titre)}</span>`;
    const haut=(o.vu?`<span class="bd coll-vu">${ic("check")}Vu</span>`:"")+(o.prix_annee?`<span class="bd tech">${coll.id==="palme"?"Palme":"Oscar"} ${+o.prix_annee}</span>`:"");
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
  function puces(){
    const cs=DONNEES.collections||[];
    const grp=[...new Set(cs.map(c=>c.groupe))];
    $("#coll-groupes").innerHTML=[`<button type="button" class="puce" data-cg="tout" aria-pressed="${GROUPE==="tout"}">Tout</button>`].concat(grp.map(g=>`<button type="button" class="puce" data-cg="${esc(g)}" aria-pressed="${GROUPE===g}">${esc((DONNEES.groupes||{})[g]||g)}</button>`)).join("");
    $("#c-coll").textContent=" "+cs.length;
    return cs;
  }
  function rendre(){
    const L=$("#coll-liste");GARDE=null;VIS=[];N=0;$("#coll-plus").hidden=true;
    if(!DONNEES){L.innerHTML=`<p class="vide">Chargement…</p>`;return}
    if(!DONNEES.pret){L.innerHTML=`<p class="vide">${esc(DONNEES.message||"Collections pas encore calculées.")}</p>`;return}
    const cs=puces();
    VIS=GROUPE==="tout"?cs:cs.filter(c=>c.groupe===GROUPE);
    L.innerHTML=VIS.length?"":`<p class="vide">Aucune collection ici${profil==="enfants"?" pour le profil Enfants":""}.</p>`;
    monter();
  }
  function monter(){
    if(DETAIL||N>=VIS.length)return;
    const L=$("#coll-liste");L.insertAdjacentHTML("beforeend",VIS.slice(N,N+PAS).map(section).join(""));N=Math.min(VIS.length,N+PAS);
    const reste=N<VIS.length;$("#coll-plus").hidden=!reste;
    if(!reste)L.insertAdjacentHTML("beforeend",`<p class="detail">${esc(DONNEES.source||"")}${typeof DONNEES.maj==="number"&&DONNEES.maj>0?" Mis à jour le "+new Date(DONNEES.maj*1000).toLocaleString("fr-FR",{day:"numeric",month:"short",hour:"2-digit",minute:"2-digit"})+".":""}</p>`);
    else if(io){io.unobserve(FIN);io.observe(FIN)}   /* repère encore visible après l'ajout : l'observateur le redit */
  }
  const FIN=$("#coll-fin"),io="IntersectionObserver" in window?new IntersectionObserver(es=>{if(es.some(e=>e.isIntersecting)&&!vue.hidden)monter()},{rootMargin:"900px 0px"}):null;
  if(io)io.observe(FIN);
  $("#coll-plus").addEventListener("click",monter);
  /* la liste est mise de côté telle quelle (rayons montés, défilement de la page et de chaque rayon), puis remise */
  function garderListe(){
    const L=$("#coll-liste");if(DETAIL||GARDE||!N)return;
    const f=document.createDocumentFragment(),y=RETOUR?YL:scrollY,x=[...L.querySelectorAll(".rangee")].map(r=>[r,r.scrollLeft]).filter(r=>r[1]>0);
    f.append(...L.childNodes);GARDE={f,y,x};$("#coll-plus").hidden=true;
  }
  function liste(auMemeEndroit){
    const de=DETAIL;DETAIL=null;
    if(!GARDE){charger();return}
    const g=GARDE;GARDE=null;$("#coll-liste").replaceChildren(g.f);$("#coll-plus").hidden=N>=VIS.length;g.x.forEach(([r,x])=>{r.scrollLeft=x});
    if(!auMemeEndroit)return;
    placer(g.y);const b=[...document.querySelectorAll("#coll-liste [data-coll]")].find(e=>e.dataset.coll===de);if(b)b.focus({preventScroll:true});
  }
  /* le navigateur remet parfois sa propre position après nous : on redit la nôtre une fois l'image dessinée */
  function placer(y){scrollTo(0,y);requestAnimationFrame(()=>{scrollTo(0,y);setTimeout(()=>{if(Math.abs(scrollY-y)>2)scrollTo(0,y)},60)})}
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
    garderListe();DETAIL=id;ORDRE=ordre||"sortie";
    const RET=`<button type="button" class="puce coll-retour" data-cretour>${ic("arrow-left")} Toutes les collections</button>`,rate=()=>{L.innerHTML=RET+`<p class="vide">Collection indisponible.</p>`};
    const L=$("#coll-liste");L.innerHTML=`<div class="grille">${sq(6)}</div>`;
    let r;try{r=await j(`/w/collection?id=${encodeURIComponent(id)}&ordre=${ORDRE}&profil=${profil}`)}catch(e){if(DETAIL===id)rate();return}
    if(DETAIL!==id)return;   /* revenu à la liste entre-temps */
    const c=(r.collections||[])[0];if(!c){rate();return}
    const ordreBt=c.a_ordre_histoire?`<div class="coll-ordre" role="group" aria-label="Ordre"><button type="button" class="puce" data-cordre="sortie" aria-pressed="${c.ordre==="sortie"}">Ordre de sortie</button><button type="button" class="puce" data-cordre="histoire" aria-pressed="${c.ordre==="histoire"}">Ordre de l'histoire</button></div>`:"";
    L.innerHTML=`<section class="coll-sec" data-saga="${esc(id)}">${RET}<h2>${esc(c.titre)}<span class="n">${+c.n}</span></h2><p class="sous">${esc(c.sous)}${c.ordre==="histoire"?" · dans l'ordre chronologique de l'histoire":""}</p>${ordreBt}
      <div class="grille">${c.items.map(o=>tuileC(o,c)).join("")}</div>${piedC(c)}</section>`;
    window.scrollTo({top:0});
    if(window.dejaVuBouton)window.dejaVuBouton(id);
  }
  async function charger(force){
    if(charge&&!force){if(!DETAIL)rendre();return}
    if(force)GARDE=null;
    try{DONNEES=await j("/w/collections?profil="+profil);charge=true}catch(e){DONNEES={pret:false,message:"Collections indisponibles pour l'instant."}}
    if(!DETAIL)rendre();else if(DONNEES.pret)puces();
  }
  /* ---------- historique : une entrée pour l'écran Collections, une par collection ouverte ----------
     état de l'entrée : coll.p = combien d'entrées à nous sont empilées ; coll.liste = la liste est juste dessous. */
  let P=((history.state||{}).coll||{}).p||0,DEPART=null,SAUT="",RETOUR=0,YL=0;
  addEventListener("scroll",()=>{if(!RETOUR&&!DETAIL&&!vue.hidden)YL=scrollY},{passive:true});   /* « avancer » : le navigateur a déjà bougé la page quand on met la liste de côté */
  const enc=id=>"collections/"+encodeURIComponent(id);
  function empiler(h,etat){
    const dehors=vueCour!=="collections",couche=history.state&&history.state.dCouche;
    if(dehors){DEPART={v:vueCour,y:scrollY};P=0;if(!couche&&location.hash!=="#"+vueCour&&!(vueCour==="accueil"&&!location.hash))history.replaceState(history.state,"","#"+vueCour)}
    const e={coll:Object.assign({p:++P},etat)};
    if(!couche){history.pushState(e,"","#"+h);return}
    /* une feuille ou la recherche vient de se fermer : design.js retire son entrée, la nôtre se pose après */
    let fait=false;const poser=()=>{if(fait)return;fait=true;removeEventListener("popstate",vu);history[history.state&&history.state.dCouche?"replaceState":"pushState"](e,"","#"+h)},vu=()=>setTimeout(poser,0);
    addEventListener("popstate",vu);setTimeout(poser,600);
  }
  function retour(){
    const c=(history.state||{}).coll;if(c&&c.liste){history.back();return}
    history.replaceState({coll:{p:P}},"","#collections");liste();window.scrollTo({top:0});
  }
  addEventListener("popstate",()=>{
    if(SAUT){const h=SAUT;SAUT="";history.replaceState(null,"",h);return}
    P=((history.state||{}).coll||{}).p||0;RETOUR=1;setTimeout(()=>{RETOUR=0},120);
  });
  /* quitter Collections : par « retour », on retrouve l'écran d'avant là où il était ; par la barre, nos entrées sont retirées (pas de retour à vide) */
  {let av=document.body.dataset.vue;new MutationObserver(()=>{const n=document.body.dataset.vue;if(n===av)return;const quitte=av==="collections";av=n;if(!quitte)return;
    const d=DEPART,p=P;DEPART=null;
    if(RETOUR){if(d&&d.v===n)placer(d.y);return}
    P=0;if(p){SAUT="#"+n;if(location.hash&&!location.hash.startsWith("#collections"))SAUT=location.hash;history.go(-p);setTimeout(()=>{SAUT=""},1500)}
   }).observe(document.body,{attributes:true,attributeFilter:["data-vue"]})}
  document.addEventListener("click",e=>{
    const g=e.target.closest("[data-cg]");if(g){GROUPE=g.dataset.cg;if(DETAIL){GARDE=null;retour()}else rendre();window.scrollTo({top:0});return}
    const p=e.target.closest("[data-coll]");if(p){const id=p.dataset.coll;garderListe();empiler(enc(id),{liste:true});detail(id);return}
    const o=e.target.closest("[data-cordre]");if(o&&DETAIL){detail(DETAIL,o.dataset.cordre);return}
    const su=e.target.closest("[data-csuite]");if(su&&DETAIL){suite(su);return}
    if(e.target.closest("[data-cretour]"))retour()
  });

  /* intégration aux vues de la page (montrerVue est une fonction globale de page.html) */
  const origine=window.montrerVue;
  window.montrerVue=function(v,depuisHash){
    const m=/^collections(?:\/(.+))?$/.exec(v||"");if(!m)return origine(v,depuisHash);
    vueCour="collections";document.body.dataset.vue="collections";
    document.querySelectorAll(".vue").forEach(el=>el.hidden=el.id!=="vue-collections");
    document.querySelectorAll("nav.vues a").forEach(a=>{if(a.dataset.v==="collections")a.setAttribute("aria-current","page");else a.removeAttribute("aria-current")});
    stock.set("vue","collections");
    let id="";try{id=decodeURIComponent(m[1]||"")}catch(e){}
    if(!id){liste(depuisHash);return}
    if(!charge)charger();
    if(DETAIL!==id)detail(id);
  };
  /* ouvrir l'écran depuis un autre (rayon de la Médiathèque ou de l'accueil, recherche) */
  window.collecAller=function(){if(vueCour!=="collections"){empiler("collections");GARDE=null}window.montrerVue("collections");window.scrollTo({top:0})};
  lien.addEventListener("click",e=>{e.preventDefault();if(vueCour==="collections"){if(DETAIL)retour();else window.scrollTo({top:0,behavior:"smooth"});return}window.collecAller()});
  /* changement de profil : la page bascule la classe « enfants » du body */
  let enf=document.body.classList.contains("enfants");
  new MutationObserver(()=>{const n=document.body.classList.contains("enfants");if(n===enf)return;enf=n;charge=false;GARDE=null;if(DETAIL){DETAIL=null;if(vueCour==="collections")history.replaceState(history.state,"","#collections")}if(vueCour==="collections")charger(true)}).observe(document.body,{attributes:true,attributeFilter:["class"]});
  /* pwa-suite-20261224 (lot 1) : ouverture d'une collection depuis le rayon de la Médiathèque (navigation.js) */
  window.collecOuvrir=function(id){
    empiler(enc(id));window.montrerVue(enc(id));
  };
  if(/^#collections(\/|$)/.test(location.hash||""))window.montrerVue(location.hash.slice(1));
})();
