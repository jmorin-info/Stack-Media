/* pwa-suite-20261224 : « Regarder » et « Versions et qualité » (film chez toi). L'iPhone est l'écran de référence.
   Sous le bouton principal de la fiche (laiton, inchangé : il fait déjà le mieux possible, TV sinon cet appareil), UNE ligne
   « Versions et qualité » qui résume la version lue (« 4K · Dolby Vision · son Atmos · 62 Go ») et ouvre une feuille du bas :
   - une carte par version réelle (celle qui est lue d'abord, avec le sceau « Meilleure version » si rien de mieux n'existe) ;
     Image, Son, édition, taille, état en quelques mots ; les versions relevées ailleurs (IMAX, meilleure existante) avec l'écart dit honnêtement ;
   - trois actions : Regarder, Garder sur le disque (place prise et place libre dites avant de confirmer), Télécharger sur cet appareil
     (fichier original, taille et durée estimée) ; « Ne plus garder » à part, avec confirmation et la corbeille.
   - lien de streaming périmé : le message de la veille et sa proposition (« Garder sur le disque … ») ; jamais d'erreur ni de bouton mort.
   Données : GET /w/regarder/versions (regarder.py, lecture seule). Les actions réutilisent les boutons existants (tv.js, mobile.js, garder.js)
   ou la route /w/garder-local (même traitement que /api/garder-local de la box). Profil Enfants : rien (fiche réduite). */
(function(){
const $=(s,r)=>(r||document).querySelector(s);
const esc=s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const IC=n=>`<svg class="ic" aria-hidden="true"><use href="#i-${n}"/></svg>`;
const enf=()=>{try{return typeof enfants==="function"?enfants():(document.body.dataset.profil==="enfants")}catch(e){return false}};
const CACHE={};
let ENCOURS=null;

document.head.insertAdjacentHTML("beforeend",`<style id="rg-style">
.rg-chaine{display:block;margin-top:4px;font-size:13px;line-height:1.4;color:var(--t2)}
.rg-ff{display:grid;gap:10px;margin:10px 0}@media(min-width:700px){.rg-ff{grid-template-columns:1fr 1fr}}
.rg-ff-c{padding:12px;border-radius:12px;border:1px solid var(--s3);background:var(--s1)}.rg-ff-c.rg-def{border-color:var(--laiton-fond,#D4A54A)}
.rg-ff-c b{display:flex;align-items:center;gap:6px;font-size:15px}.rg-ff-c p{margin:6px 0;font-size:14px;color:var(--t2)}
.rg-cl{display:flex;align-items:center;gap:12px;width:100%;min-height:64px;padding:10px 14px;margin:0 0 8px;border-radius:12px;border:1px solid var(--s3);background:var(--s1);color:var(--t1);font:inherit;text-align:left;cursor:pointer}
.rg-cl span{flex:1;min-width:0;display:flex;flex-direction:column;gap:2px}.rg-cl b{font-size:16px;font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.rg-cl small{font-size:14px;color:var(--t2)}.rg-cl>svg{color:var(--t3);flex:none}
#s-choisir{max-width:560px}
.rg-entree{display:flex;align-items:center;gap:12px;width:100%;min-height:52px;margin:8px 0 0;padding:10px 14px;border-radius:12px;border:1px solid var(--s3);background:transparent;color:var(--t1);text-align:left;font:inherit;cursor:pointer}
.rg-entree>svg{flex:none;color:var(--laiton)}
.rg-entree .rg-t{flex:1;min-width:0;display:flex;flex-direction:column;gap:2px}
.rg-entree b{font-weight:600;font-size:15px}
.rg-entree small{color:var(--t2);font-size:13px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.rg-entree .rg-fl{color:var(--t2)}
.rg-alerte{margin:0 0 12px;padding:12px 14px;border-radius:12px;background:color-mix(in srgb,var(--laiton) 12%,transparent);color:var(--t1);font-size:15px;line-height:1.45}
.rg-alerte b{display:block;margin-bottom:4px}
.rg-v{margin:0 0 12px;padding:14px;border-radius:12px;background:var(--s1);border:1px solid var(--s3)}
.rg-v.rg-def{border-color:var(--laiton)}
.rg-v h4{display:flex;align-items:center;flex-wrap:wrap;gap:8px;margin:0 0 8px;font-size:16px;font-weight:600}
.rg-sceau{display:inline-flex;align-items:center;gap:4px;padding:2px 8px;border-radius:999px;background:var(--laiton-fond,#D4A54A);color:var(--sur-laiton,#15100A);font-size:12px;font-weight:600}
.rg-sceau svg{width:14px;height:14px}
.rg-v dl{display:grid;grid-template-columns:auto 1fr;gap:4px 12px;margin:0;font-size:14px;line-height:1.4}
.rg-v dt{color:var(--t2)}.rg-v dd{margin:0}
.rg-v .rg-etat{margin:8px 0 0;font-size:14px;color:var(--t2)}
.rg-v .rg-ecart{margin:6px 0 0;font-size:14px;color:var(--t1)}
.rg-acts{display:flex;flex-direction:column;gap:8px;margin:4px 0 12px}
.rg-acts button,.rg-ne-plus{display:flex;align-items:center;gap:12px;width:100%;min-height:48px;padding:10px 14px;border-radius:12px;font:inherit;font-size:16px;text-align:left;cursor:pointer}
.rg-acts button{border:1px solid var(--s3);background:var(--s1);color:var(--t1)}
.rg-acts button:disabled,.rg-acts button.rg-prim:disabled{background:var(--s2)!important;border-color:var(--s3)!important;color:var(--t3)!important;opacity:1}   /* revue n° 20 : bouton désactivé lisible (avant : texte noir sur #26262A, 1,39:1) */
.rg-acts button.rg-prim{background:var(--laiton-fond,#D4A54A);border-color:var(--laiton-fond,#D4A54A);color:var(--sur-laiton,#15100A);font-weight:600}
.rg-acts button span,.rg-ne-plus span{flex:1;display:flex;flex-direction:column;gap:2px}
.rg-acts small{font-size:13px;opacity:.8;font-weight:400}
.rg-ne-plus{margin-top:16px;border:0;background:transparent;color:var(--bad)}
.rg-pied{margin:12px 0 0;font-size:13px;color:var(--t2);line-height:1.4}
</style>`);

function go(x){return x?String(Math.round(x*10)/10).replace(".",",")+" Go":""}
function lire(tmdb,force){
  const k=String(tmdb);
  if(!force&&CACHE[k]&&Date.now()-CACHE[k].t<60000)return Promise.resolve(CACHE[k].v);
  return fetch("/w/regarder/versions?type=movie&tmdb="+encodeURIComponent(tmdb),{credentials:"same-origin"})
    .then(r=>r.ok?r.json():null).catch(()=>null).then(v=>{if(v&&v.ok)CACHE[k]={t:Date.now(),v};return v&&v.ok?v:null});
}
function etatGarde(tmdb){
  return fetch(`/w/garder-local/etat?type=movie&tmdb=${encodeURIComponent(tmdb)}`,{credentials:"same-origin"}).then(r=>r.ok?r.json():null).catch(()=>null);
}
const vise=q=>{const b=document.querySelector("#f-options "+q);if(b&&!b.disabled){b.click();return true}return false};

/* ---------- la ligne sous le bouton principal ---------- */
async function entree(){
  const O=window.optFiche&&window.optFiche();if(!O||!O.o||O.o.type!=="movie"||!O.d||enf())return;
  const T=O.d.telecharger||{};if(!T.present)return;
  const z=$("#d-principal");if(!z)return;
  let b=z.querySelector(".rg-entree");
  if(!b){b=document.createElement("button");b.type="button";b.className="rg-entree";
    b.innerHTML=`${IC("film")}<span class="rg-t"><b>Versions et qualité</b><small></small></span><span class="rg-fl">${IC("chevron-right")}</span>`;
    b.addEventListener("click",()=>ouvrir(O.o));z.appendChild(b)}
  b.dataset.tmdb=O.o.tmdb;
  const v=await lire(O.o.tmdb);
  const s=b.querySelector("small");
  const t=v&&v.resume?v.resume:"Ce qui est chez toi et ce qui existe ailleurs";
  if(s.textContent!==t)s.textContent=t;
  b.setAttribute("aria-label","Versions et qualité : "+t);
  /* lien de streaming périmé : dit sous le bouton, avec l'action complète (pas seulement dans la feuille) */
  let al=z.querySelector(".rg-lien");const L=v&&v.lien;
  const mort=L&&(L.etat==="a-renouveler"||L.etat==="introuvable");
  if(!mort){if(al)al.remove();return}
  if(!al){al=document.createElement("div");al.className="rg-alerte rg-lien";al.setAttribute("role","status");z.appendChild(al)}
  const p=L.proposition||{};
  al.innerHTML=`<b>${L.etat==="introuvable"?"Le lien de streaming est perdu":"Le lien de streaming est à renouveler"}</b>${esc(L.message||"La station s'en occupe toute seule.")}`
    +(p.possible?`<div class="rg-acts" style="margin:10px 0 0"><button type="button" data-rg-garder-lien>${IC("hard-drive")}<span>Garder sur le disque<small>${esc(p.texte||"")}${p.besoin_go!=null?" · prend "+go(p.besoin_go):""}${p.reste_apres_go!=null?" · il restera "+go(p.reste_apres_go):""}</small></span></button></div>`
      :(p.texte?`<br>${esc(p.texte)} (place insuffisante pour l'instant)`:""));
  const bg=al.querySelector("[data-rg-garder-lien]");
  if(bg)bg.onclick=async()=>{
    const t=[p.besoin_go!=null?"Place prise : "+go(p.besoin_go)+(p.disque?" sur le disque "+p.disque:"")+".":"",p.reste_apres_go!=null?"Il restera "+go(p.reste_apres_go)+".":"",
      "Copie à l'identique, vérifiée ; le film ne dépendra plus du lien de streaming."].filter(Boolean).join("\n");
    if(!await window.confirmerFeuille("Garder sur le disque",t,"Garder"))return;
    bg.disabled=true;
    try{const r=await fetch("/w/garder-local",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},
        body:JSON.stringify({type:"movie",tmdb:+O.o.tmdb,action:"garder",profil:typeof profil==="string"?profil:"parent",origine:"8480"})});
      const d=await r.json().catch(()=>({}));if(typeof msg==="function")msg(d.message||(d.ok?"Copie demandée : elle se fera à un moment calme.":"La copie n'a pas pu être demandée pour l'instant."));
    }catch(e){if(typeof msg==="function")msg("La station ne répond pas : réessaie dans un moment.")}
    bg.disabled=false;delete CACHE[String(O.o.tmdb)];
  };
}

/* ---------- la feuille ---------- */
function carte(x){
  const titre=x.possedee?(x.edition||(x.defaut?"La version que tu as":"Autre version chez toi")):(x.edition?x.edition+" (existe ailleurs)":"Meilleure version existante");
  const sceau=x.meilleure?`<span class="rg-sceau">${IC("star")}Meilleure version</span>`:"";
  const lignes=x.possedee
    ?`<dl><dt>Image</dt><dd>${esc(x.image)||"—"}${x.chaine?`<small class="rg-chaine">${esc(x.chaine)}</small>`:""}</dd><dt>Son</dt><dd>${esc(x.son)||"—"}</dd>${x.taille_txt?`<dt>Taille</dt><dd>${esc(x.taille_txt)}</dd>`:""}</dl>`
    :`<dl><dt>Version</dt><dd>${esc(x.texte)}</dd></dl>`;
  return `<div class="rg-v${x.defaut?" rg-def":""}"><h4>${esc(titre)}${sceau}</h4>${lignes}<p class="rg-etat">${esc(x.etat||"")}</p>${x.ecart?`<p class="rg-ecart">${esc(x.ecart)}</p>`:""}</div>`;
}
async function ouvrir(o){
  if(!window.designFeuille)return;
  const dl=window.designFeuille("rg-feuille","Versions et qualité");const c=dl.querySelector(".d-feuille-c");
  c.innerHTML=`<p class="rg-pied">${IC("loader-circle")} Lecture des versions…</p>`;
  if(!dl.open)dl.showModal();
  ENCOURS=o;
  const [v,g]=await Promise.all([lire(o.tmdb,true),etatGarde(o.tmdb)]);
  if(ENCOURS!==o)return;
  rendre(c,o,v,g);
}
function rendre(c,o,v,g){
  if(!v||!v.versions||!v.versions.length){
    c.innerHTML=`<p class="rg-pied">Les versions ne sont pas lisibles pour l'instant. « Regarder » fonctionne comme d'habitude.</p>`+actions(o,null,g,null);brancher(c,o,null,g,null);return}
  const def=v.versions.find(x=>x.defaut)||v.versions[0];
  let h="";
  const L=v.lien;
  if(L&&(L.etat==="a-renouveler"||L.etat==="introuvable")){
    const p=L.proposition||{};
    h+=`<div class="rg-alerte" role="status"><b>${L.etat==="introuvable"?"Le lien de streaming est perdu":"Le lien de streaming est à renouveler"}</b>${esc(L.message||"La station s'en occupe toute seule.")}${p.texte?"<br>"+esc(p.texte)+(p.possible===false?" (place insuffisante pour l'instant)":""):""}</div>`;
  }
  h+=actions(o,def,g,L);
  h+=v.versions.map(carte).join("");
  if(v.existante&&v.existante.connue===false)h+=`<p class="rg-pied">Le relevé des versions qui existent ailleurs n'est pas encore disponible pour ce film.</p>`;
  else if(v.existante&&v.existante.releve)h+=`<p class="rg-pied">Versions existantes relevées le ${esc(String(v.existante.releve).slice(0,10).split("-").reverse().join("/"))}. Rien n'est téléchargé sans ton accord.</p>`;
  if(g&&g.etat==="sur_le_disque"&&g.peut_revenir)h+=`<button type="button" class="rg-ne-plus" data-rg="ne-plus">${IC("trash-2")}<span>Ne plus garder sur le disque<small>La copie part dans la corbeille (30 jours), le film reste en streaming</small></span></button>`;
  c.innerHTML=h;brancher(c,o,def,g,L);
}
function actions(o,def,g,L){
  const el=$("#f-options");
  const tv=el&&el.querySelector(".tv-bt.tv-lire"),tel=el&&el.querySelector('#tel-film [data-t="ici-orig"],#tel-film [data-t="vlc"]');
  const telDl=el&&el.querySelector('#tel-film [data-t="vlc"],#tel-film [data-t="dl-orig"],#tel-film [data-t="infuse"]');
  let h=`<div class="rg-acts">`;
  if(tv||tel)h+=`<button type="button" class="rg-prim" data-rg="regarder">${IC(tv?"tv":"play")}<span>Regarder<small>${tv?"Sur la TV, en meilleure qualité":"Sur cet appareil, fichier original"}</small></span></button>`;
  if(g&&g.dans_mediatheque&&g.eligible&&(g.etat==="aucun"||g.etat==="refuse"||g.etat==="echec_definitif")){
    const pris=(def&&def.taille_txt)||g.taille_txt||"";
    const libre=L&&L.proposition&&L.proposition.reste_apres_go!=null?"il restera "+go(L.proposition.reste_apres_go):(g.place_txt?"place libre "+g.place_txt:"");
    h+=g.place_suffisante===false
      ?`<p class="rg-pied">Garder sur le disque : place insuffisante pour ce film aujourd'hui${g.place_txt?" ("+esc(g.place_txt)+" libres)":""}.</p>`
      :`<button type="button" data-rg="garder">${IC("hard-drive")}<span>Garder sur le disque<small>${esc([pris?"prend "+pris:"",libre].filter(Boolean).join(" · ")||"copie à l'identique, vérifiée")}</small></span></button>`;
  }else if(g&&g.etat&&g.etat!=="aucun"&&g.libelle){
    h+=`<p class="rg-pied">${IC("hard-drive")} ${esc(g.libelle)}</p>`;
  }
  if(telDl&&def&&def.taille_go){
    const min=Math.max(1,Math.round(def.taille_go*1000/25/60));   // hypothèse : environ 25 Mo/s sur le Wi-Fi de la maison
    h+=`<button type="button" data-rg="telecharger">${IC("download")}<span>Télécharger sur cet appareil<small>Fichier original, ${esc(def.taille_txt)} · environ ${min<60?min+" min":Math.floor(min/60)+" h"+(min%60?" "+String(min%60).padStart(2,"0"):"")} à la maison · s'ouvre dans VLC ou Infuse</small></span></button>`;
  }
  return h+`</div>`;
}
function brancher(c,o,def,g,L){
  c.querySelectorAll("[data-rg]").forEach(b=>b.addEventListener("click",async()=>{
    const a=b.dataset.rg,dl=c.closest("dialog");
    if(a==="regarder"){dl.close();if(!vise(".tv-bt.tv-lire"))vise('#tel-film [data-t="ici-orig"],#tel-film [data-t="vlc"]');return}
    if(a==="telecharger"){dl.close();vise('#tel-film [data-t="vlc"],#tel-film [data-t="dl-orig"],#tel-film [data-t="infuse"]');return}
    if(a==="ne-plus"){dl.close();vise('[data-g="retour"]');return}
    if(a==="garder"){
      const pris=(def&&def.taille_txt)||g.taille_txt||"";
      const reste=L&&L.proposition&&L.proposition.reste_apres_go!=null?go(L.proposition.reste_apres_go):"";
      const t=[pris?"Place prise : "+pris+".":"",reste?"Il restera "+reste+" sur le disque.":(g.place_txt?"Place libre aujourd'hui : "+g.place_txt+".":""),
        "Copie à l'identique, vérifiée ; elle se met en pause pendant les lectures sur la télé."].filter(Boolean).join("\n");
      dl.close();
      if(!await window.confirmerFeuille("Garder sur le disque",t,"Garder"))return;
      try{const r=await fetch("/w/garder-local",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},
          body:JSON.stringify({type:"movie",tmdb:+o.tmdb,action:"garder",profil:typeof profil==="string"?profil:"parent",origine:"8480"})});
        const d=await r.json().catch(()=>({}));if(typeof msg==="function")msg(d.message||(d.ok?"Copie demandée : elle se fera à un moment calme.":"La copie n'a pas pu être demandée pour l'instant."));
      }catch(e){if(typeof msg==="function")msg("La station ne répond pas : réessaie dans un moment.")}
      delete CACHE[String(o.tmdb)];
    }
  }));
}
{const prev=window.ficheReplisApres;window.ficheReplisApres=function(){if(prev)prev();try{entree()}catch(e){}}}
window.regarderVersions=ouvrir;
/* « À choisir » (audit d'expert) : sur l'accueil, une carte par film dont le remplacement attend ton avis ; deux boutons, rien d'autre. */
async function choix(){
  const acc=document.getElementById("vue-accueil");if(!acc)return;
  let s=document.getElementById("s-choisir");
  if(enf()){if(s)s.remove();return}
  let d=null;try{const r=await fetch("/w/a-choisir",{credentials:"same-origin"});d=r.ok?await r.json():null}catch(e){}
  const F=d&&d.ok?(d.films||[]).filter(x=>!x.decide):[];
  if(!F.length){if(s)s.remove();return}
  if(!s){s=document.createElement("section");s.id="s-choisir";const ap=document.getElementById("s-encours");if(ap)ap.after(s);else acc.prepend(s)}
  const sans=(t,d)=>{const r=String(t||"").replace(new RegExp("^"+d+"\\s*:?\\s*","i"),"");return r?r[0].toUpperCase()+r.slice(1):r};
  const cote=(t,x)=>`<dt>${t}</dt><dd>${esc([x.texte||[x.image,x.son].filter(Boolean).join(" · "),x.edition,x.taille_go?go(x.taille_go):""].filter(Boolean).join(" · "))}</dd>`;
  /* pwa-suite-20261224 (vitrine, revue n° 5) : sur l'accueil, une ligne compacte par film ; le détail et la décision dans une feuille */
  CH=F;
  s.innerHTML=`<h2>À choisir<span class="n"> ${F.length}</span></h2>`
    +F.map((x,i)=>`${i===2?`<details class="rg-plus"><summary style="min-height:44px;display:flex;align-items:center;color:var(--laiton-txt,var(--laiton));cursor:pointer">Voir les ${F.length-2} autres</summary>`:""}<button type="button" class="rg-cl" data-choix-ouvrir="${i}"><span><b>${esc(x.titre)}${x.annee?" ("+esc(x.annee)+")":""}</b><small>${x.autre?"Remux ou "+esc(x.autre.edition||"autre édition")+" : à toi de trancher":"Une autre version existe : à toi de trancher"}</small></span>${IC("chevron-right")}</button>`).join("")+(F.length>2?"</details>":"");
}
let CH=[];
function carteChoix(x){
  const sans=(t,d)=>{const r=String(t||"").replace(new RegExp("^"+d+"\\s*:?\\s*","i"),"");return r?r[0].toUpperCase()+r.slice(1):r};
  const ligne=v=>esc([v.texte||[v.image,v.son].filter(Boolean).join(" · "),v.edition,v.taille_go?go(v.taille_go):"",v.debit_mbits?String(Math.round(v.debit_mbits)).replace(".",",")+" Mb/s":""].filter(Boolean).join(" · "));
  const cote=(t,v)=>`<dt>${t}</dt><dd>${ligne(v)}</dd>`;
  const gp=(g,p)=>`${g?`<dt>Tu gagnes</dt><dd>${esc(sans(g,"Tu gagnes"))}</dd>`:""}${p?`<dt>Tu perds</dt><dd>${esc(sans(p,"Tu perds"))}</dd>`:""}`;
  const garder=`<button type="button" data-choix="garder" data-cle="${esc(x.cle)}">${IC("check")}<span>Garder la mienne<small>On ne te le redemandera pas pour cette version</small></span></button>`;
  if(x.autre){   /* pwa-suite-20261224 : face à face, le remux par défaut, l'autre édition à côté avec son débit ; trois actions */
    const F=x.face_a_face||{};
    return `<div class="rg-v"><h4>${esc(x.titre)}${x.annee?" ("+esc(x.annee)+")":""}</h4><dl>${cote("Ta version",x.possede)}</dl>
      <div class="rg-ff"><div class="rg-ff-c rg-def"><b>${IC("star")} Par défaut : ${esc(x.candidate.edition||"remux du disque")}</b><p>${esc(F.defaut||ligne(x.candidate))}</p><dl>${cote("Version",x.candidate)}${gp(x.gagne,x.perd)}</dl></div>
        <div class="rg-ff-c"><b>À côté : ${esc(x.autre.edition||"autre édition")}</b><p>${esc(F.autre||ligne(x.autre))}</p><dl>${cote("Version",x.autre)}${gp(x.autre.gagne,x.autre.perd)}</dl></div></div>
      ${x.autre.raison||x.raison?`<p class="rg-etat">${esc(x.autre.raison||x.raison)}</p>`:""}
      <div class="rg-acts" style="margin:12px 0 0"><button type="button" class="rg-prim" data-choix="prendre" data-cle="${esc(x.cle)}">${IC("circle-arrow-up")}<span>Prendre le ${esc(x.candidate.edition||"remux")}<small>${esc(ligne(x.candidate))} · la tienne va dans la corbeille (30 jours)</small></span></button>
      <button type="button" data-choix="prendre" data-cle="${esc(x.autre.cle)}">${IC("circle-arrow-up")}<span>Prendre la version ${esc(x.autre.edition||"autre")}<small>${esc(ligne(x.autre))}</small></span></button>
      ${garder}</div></div>`}
  return `<div class="rg-v"><h4>${esc(x.titre)}${x.annee?" ("+esc(x.annee)+")":""}</h4><dl>${cote("Ta version",x.possede)}${cote("L'autre",x.candidate)}
      ${gp(x.gagne,x.perd)}</dl>${x.raison?`<p class="rg-etat">${esc(x.raison)}</p>`:""}
      <div class="rg-acts" style="margin:12px 0 0"><button type="button" class="rg-prim" data-choix="prendre" data-cle="${esc(x.cle)}">${IC("circle-arrow-up")}<span>Prendre l'autre version<small>La tienne va dans la corbeille (30 jours)</small></span></button>
      ${garder}</div></div>`;
}

document.addEventListener("click",ev=>{
  const b=ev.target.closest("[data-choix-ouvrir]");if(!b||!window.designFeuille)return;
  const x=CH[+b.dataset.choixOuvrir];if(!x)return;
  const dl=window.designFeuille("rg-choix","À choisir");const c=dl.querySelector(".d-feuille-c");
  c.innerHTML=carteChoix(x)+(x.tmdb?`<button type="button" class="rg-cl" data-choix-fiche="${+x.tmdb}"><span><b>Voir la fiche du film</b><small>Toutes les versions, « Regarder »</small></span>${IC("chevron-right")}</button>`:"");
  if(!dl.open)dl.showModal();
});
document.addEventListener("click",ev=>{
  const b=ev.target.closest("[data-choix-fiche]");if(!b)return;const dl=b.closest("dialog");if(dl)dl.close();
  if(typeof ouvrirFiche==="function")ouvrirFiche({type:"movie",tmdb:+b.dataset.choixFiche,titre:"",_m:"choisir"});
});
document.addEventListener("click",async ev=>{
  const b=ev.target.closest("[data-choix]");if(!b)return;
  if(b.dataset.choix==="prendre"&&!await window.confirmerFeuille("Prendre l'autre version","Elle sera prise aux heures creuses ; ta version actuelle ira dans la corbeille (30 jours).","Prendre"))return;
  b.disabled=true;
  let d;try{const r=await fetch("/w/a-choisir/decision",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify({cle:b.dataset.cle,decision:b.dataset.choix})});d=await r.json().catch(()=>({}))}
  catch(e){d={ok:false,message:"La station ne répond pas : réessaie dans un moment."}}
  if(typeof msg==="function")msg(d.message||(d.ok?"C'est noté.":"Choix non enregistré."));
  b.disabled=false;if(d.ok){const dl=b.closest("dialog#rg-choix");if(dl)dl.close();choix()}
});
setTimeout(choix,1500);

/* pwa-suite-20261224 : « Vient de sortir » (/w/vient-de-sortir, fichier nouveautes.json préparé par la station) : ce qui est réellement paru,
   d'abord ce que tu attends, puis ce qui te ressemble. Aucun nom de site à l'écran : « paru », « en français », « prenable ». Rien sans fichier. */
const OUI={oui:"Prenable",non:"Pas prenable pour l'instant",inconnu:"Prenable : à vérifier"};
const RAISON={attendu:"Tu l'attends","ma-liste":"Dans Ma liste",saga:"Suite d'une saga que tu as",suivi:"Série que tu suis",gouts:"Te ressemble"};
let VS=[];
async function vient(){
  const acc=document.getElementById("vue-accueil");if(!acc)return;
  let s=document.getElementById("s-vient");
  if(enf()){if(s)s.remove();return}
  let d=null;try{const r=await fetch("/w/vient-de-sortir",{credentials:"same-origin"});d=r.ok?await r.json():null}catch(e){}
  VS=d&&d.ok?d.elements||[]:[];
  if(!VS.length){if(s)s.remove();return}
  if(!s){s=document.createElement("section");s.id="s-vient";const ap=document.getElementById("s-choisir")||document.getElementById("s-encours");if(ap)ap.after(s);else acc.prepend(s)}
  const ligne=(x,i)=>{const quoi=x.genre==="tv"||x.saison?`Saison ${esc(x.saison||"")}${x.saison_complete?" complète":x.episodes?" · "+esc(Array.isArray(x.episodes)?x.episodes.length+" épisode"+(x.episodes.length>1?"s":""):x.episodes):""}`:(x.annee?esc(x.annee):"");
    const q=String(x.qualite||"").replace(/\s*\(annoncé dans le nom\)/,"");
    const p=[x.paru?"Paru "+esc(x.paru):"",q?esc(q)+(/annoncé dans le nom/.test(x.qualite||"")?" (annoncé)":""):"",x.taille_go?go(x.taille_go):"",x.francais===true?"en français":x.francais===false?"pas en français":""].filter(Boolean).join(" · ");
    const pq=(x.pourquoi||[]).map(r=>RAISON[r]||r).filter(Boolean).join(" · ");
    const ouvrable=x.tmdb&&x.genre!=="tv";
    return `<div class="rg-v"><h4>${esc(x.titre)}${quoi?` <small style="color:var(--t2);font-weight:400">${quoi}</small>`:""}</h4>${pq?`<p class="rg-etat" style="color:var(--laiton)">${esc(pq)}</p>`:""}<p class="rg-etat">${p}</p><p class="rg-etat">${esc(OUI[x.prenable]||"")}</p>
      ${ouvrable?`<div class="rg-acts" style="margin:10px 0 0"><button type="button" data-vient="${i}">${IC("clapperboard")}<span>Regarder / Versions et qualité<small>Ouvre la fiche : rien n'est pris sans ton choix</small></span></button></div>`:""}</div>`};
  s.innerHTML=`<h2>Vient de sortir<span class="n">${VS.length}</span></h2><p class="sous">Réellement paru ces 7 derniers jours, d'abord ce que tu attends.</p>`
    +VS.map((x,i)=>(i===3?`<details class="rg-plus"><summary style="min-height:44px;display:flex;align-items:center;color:var(--laiton);cursor:pointer">Voir les ${VS.length-3} autres</summary>`:"")+ligne(x,i)).join("")+(VS.length>3?"</details>":"");
}
document.addEventListener("click",ev=>{const b=ev.target.closest("[data-vient]");if(!b)return;const x=VS[+b.dataset.vient];
  if(x&&typeof ouvrirFiche==="function")ouvrirFiche({type:"movie",tmdb:+x.tmdb,titre:x.titre,annee:x.annee,_m:"vient"})});
setTimeout(vient,1700);

})();
