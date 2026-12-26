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
.rg-chaine{display:block;margin-top:4px;font-size:14px;line-height:1.4;color:var(--t2)}
.rg-ff{display:grid;gap:10px;margin:10px 0}@media(min-width:700px){.rg-ff{grid-template-columns:1fr 1fr}}
.rg-ff-c{padding:12px;border-radius:12px;border:1px solid var(--s3);background:var(--s1)}.rg-ff-c.rg-def{border-color:var(--laiton-fond,#D4A54A)}
.rg-ff-c b{display:flex;align-items:center;gap:6px;font-size:16px}.rg-ff-c p{margin:6px 0;font-size:14px;color:var(--t2)}
.rg-cl{display:flex;align-items:center;gap:12px;width:100%;min-height:64px;padding:10px 14px;margin:0 0 8px;border-radius:12px;border:1px solid var(--s3);background:var(--s1);color:var(--t1);font:inherit;text-align:left;cursor:pointer}
.rg-cl span{flex:1;min-width:0;display:flex;flex-direction:column;gap:2px}.rg-cl b{font-size:16px;font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.rg-cl small{font-size:14px;color:var(--t2)}.rg-cl>svg{color:var(--t3);flex:none}
#s-choisir{max-width:560px}
.rg-entree{display:flex;align-items:center;gap:12px;width:100%;min-height:52px;margin:8px 0 0;padding:10px 14px;border-radius:12px;border:1px solid var(--s3);background:transparent;color:var(--t1);text-align:left;font:inherit;cursor:pointer}
.rg-entree>svg{flex:none;color:var(--laiton)}
.rg-entree .rg-t{flex:1;min-width:0;display:flex;flex-direction:column;gap:2px}
.rg-entree b{font-weight:600;font-size:16px}
.rg-entree small{color:var(--t2);font-size:14px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.rg-entree .rg-fl{color:var(--t2)}
.rg-alerte{margin:0 0 12px;padding:12px 14px;border-radius:12px;background:color-mix(in srgb,var(--laiton) 12%,transparent);color:var(--t1);font-size:16px;line-height:1.45}
.rg-alerte b{display:block;margin-bottom:4px}
.rg-v{margin:0 0 12px;padding:14px;border-radius:12px;background:var(--s1);border:1px solid var(--s3)}
.rg-v.rg-def{border-color:transparent}
.rg-v h4{display:flex;align-items:center;flex-wrap:wrap;gap:8px;margin:0 0 8px;font-size:16px;font-weight:600}
.rg-sceau{display:inline-flex;align-items:center;gap:4px;padding:2px 8px;border-radius:999px;background:var(--laiton-fond,#D4A54A);color:var(--sur-laiton,#15100A);font-size:12px;font-weight:600}
.rg-sceau svg{width:14px;height:14px}
.rg-v dl{display:grid;grid-template-columns:auto 1fr;gap:4px 12px;margin:0;font-size:14px;line-height:1.4}
.rg-v dt{color:var(--t2)}.rg-v dd{margin:0}
.rg-v .rg-etat{margin:8px 0 0;font-size:14px;color:var(--t2);overflow-wrap:anywhere}
.rg-v .rg-ecart{margin:6px 0 0;font-size:14px;color:var(--t1)}
.rg-v dd small.rg-dbl{display:block;font-size:12px;color:var(--t2);margin-top:2px}
.rg-detail{margin:12px 0 0;border-top:1px solid var(--s3);padding-top:4px}.rg-detail summary{min-height:44px;display:flex;align-items:center;font-size:14px;font-weight:600;cursor:pointer}
.rg-nom{font:12px/1.5 ui-monospace,Menlo,monospace;color:var(--t3);overflow-wrap:anywhere;margin:4px 0 0}
.rg-perd{display:flex;gap:8px;align-items:flex-start;margin:8px 0 0;font-size:14px;line-height:1.4;color:var(--t2)}
.rg-perd>svg{flex:none;width:18px;height:18px;margin-top:1px;color:var(--t3)}
.rg-perd.rg-perd-oui{color:var(--t1);font-weight:600}.rg-perd.rg-perd-oui>svg{color:var(--warn,#E0A03C)}
.rg-gagne{margin:8px 0 0;font-size:14px;color:var(--t1)}
.rg-acts{display:flex;flex-direction:column;gap:8px;margin:4px 0 12px}
.rg-verdict{margin:0 0 16px}#rg-feuille .rg-vt{margin:0 0 4px;font-size:20px;font-weight:600;color:var(--t1)}.rg-verdict p{margin:0;color:var(--t2)}
.rg-voir{display:inline-flex;align-items:center;gap:6px;min-height:44px;margin-top:8px;padding:0 16px;border-radius:12px;border:1px solid var(--s3);background:var(--s2);color:var(--t1);font:inherit;font-size:14px;font-weight:600;cursor:pointer}
.rg-voir svg{width:16px;height:16px}
.rg-sur{margin:0 0 4px;font-size:12px;font-weight:600;letter-spacing:.02em;color:var(--t2)}.rg-def .rg-sur,.rg-sur-l{color:var(--laiton-txt,var(--laiton,#D4A54A))}
.rg-pst{display:inline-flex;align-items:center;min-height:24px;padding:2px 8px;border-radius:999px;background:var(--s2);color:var(--t1);font-size:12px;font-weight:600}
.rg-v .rg-pst{background:var(--s3)}
.rg-eq{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin:10px 0 0}.rg-eq small{color:var(--t2);font-size:12px}
.rg-eq-amb .rg-pst{color:var(--ambre,#E8C06A)}
#rg-conseillee{scroll-margin-top:8px}
@media(min-width:900px){#rg-feuille{width:960px;max-width:960px}#rg-feuille .rg-grille{display:grid;grid-template-columns:340px 1fr;gap:24px;align-items:start}
  #rg-feuille .rg-g{position:sticky;top:0}}
.rg-acts button,.rg-ne-plus{display:flex;align-items:center;gap:12px;width:100%;min-height:48px;padding:10px 14px;border-radius:12px;font:inherit;font-size:16px;text-align:left;cursor:pointer}
.rg-acts button{border:1px solid var(--s3);background:var(--s1);color:var(--t1)}
.rg-acts button:disabled,.rg-acts button.rg-prim:disabled{background:var(--s2)!important;border-color:var(--s3)!important;color:var(--t3)!important;opacity:1}   /* revue n° 20 : bouton désactivé lisible (avant : texte noir sur #26262A, 1,39:1) */
.rg-acts button.rg-prim{background:var(--laiton-fond,#D4A54A);border-color:var(--laiton-fond,#D4A54A);color:var(--sur-laiton,#15100A);font-weight:600}
.rg-acts button span,.rg-ne-plus span{flex:1;display:flex;flex-direction:column;gap:2px}
.rg-acts small{font-size:14px;opacity:.8;font-weight:400}
.rg-ne-plus{margin-top:16px;border:0;background:transparent;color:var(--bad)}
.rg-pied{margin:12px 0 0;font-size:14px;color:var(--t2);line-height:1.4}
/* lot V (ECARTS C1 à C6, D1, D2) : laiton réservé à l'action principale ; surfaces sans contour ; surtitre en capitales ; poignée de 44 px */
#rg-feuille .rg-v,#rg-feuille .rg-ff-c,#rg-choix .rg-v,#rg-choix .rg-ff-c,#rg-choix .rg-cl{border:0!important;background:var(--s2)}
#rg-choix .d-feuille-t .fermer{background:transparent!important}
#rg-choix .rg-sur{text-transform:uppercase;letter-spacing:.06em;font-size:12px}
/* lot « erreurs et mots » (restes du lot V) : B1 fiche à cinq lignes, B2 familles, B3 lignes repliées, B5 onglets, B6 pied de « Ta version », B7 pastilles */
.rg-fam{margin:16px 0 8px}.rg-fam h4{margin:0;font-size:16px;font-weight:600;color:var(--t1)}.rg-fam p{margin:2px 0 0;font-size:14px;color:var(--t2)}
.rg-autre{padding:0!important;overflow:hidden}
.rg-rep{display:flex;align-items:center;gap:12px;width:100%;min-height:56px;padding:10px 14px;border:0;background:transparent;color:var(--t1);font:inherit;text-align:left;cursor:pointer}
.rg-rep>span:first-child{flex:1;min-width:0;display:flex;flex-direction:column;gap:2px}.rg-rep b{font-size:16px;font-weight:600}.rg-rep small{font-size:14px;color:var(--t2)}
.rg-rep>.ic{flex:none;width:20px;height:20px;color:var(--t2);transition:transform .2s}.rg-rep[aria-expanded="true"]>.ic{transform:rotate(180deg)}
.rg-rep-c{padding:0 14px 14px}.rg-rep-c[hidden]{display:none}
.rg-pied12{margin:10px 0 0;font-size:12px;line-height:1.4;color:var(--t2);overflow-wrap:anywhere}
.rg-v .rg-acts{margin:12px 0 0}.rg-v .rg-acts button{background:var(--s3);border-color:transparent}.rg-v .rg-ne-plus{margin-top:8px;padding-left:0;padding-right:0}
.rg-tabs{display:flex;gap:4px;margin:0 0 12px;overflow-x:auto;scrollbar-width:none}.rg-tabs::-webkit-scrollbar{display:none}
.rg-tabs button{flex:none;min-height:44px;padding:0 14px;border:0;border-bottom:2px solid transparent;background:transparent;color:var(--t2);font:inherit;font-size:14px;font-weight:600;cursor:pointer;white-space:nowrap}
.rg-tabs button[aria-selected="true"]{color:var(--t1);border-bottom-color:var(--t1)}
.rg-lire{display:flex;align-items:center;justify-content:center;gap:8px;width:100%;min-height:44px;margin:12px 0 0;padding:0 16px;border-radius:12px;border:0;background:var(--s3);color:var(--t1);font:inherit;font-size:16px;font-weight:600;cursor:pointer}
.rg-psts{display:flex;flex-wrap:wrap;gap:6px;margin:10px 0 0}
@media(prefers-reduced-motion:reduce){.rg-rep>.ic{transition:none}}
#rg-feuille .d-feuille-t h3:focus{outline:none!important;box-shadow:none!important}
#rg-feuille .rg-sur{text-transform:uppercase;letter-spacing:.06em;font-size:12px}
#rg-feuille .d-feuille-t .fermer{background:transparent!important}
#rg-feuille .rg-detail summary{gap:6px}#rg-feuille .rg-detail summary .ic{transition:transform .2s}#rg-feuille .rg-detail[open] summary .ic{transform:rotate(180deg)}
#rg-feuille .rg-detail summary::-webkit-details-marker{display:none}#rg-feuille .rg-detail summary{list-style:none}
#rg-feuille .rg-vt{display:flex;align-items:flex-start;gap:8px}#rg-feuille .rg-vt .ic{flex:none;width:22px;height:22px;margin-top:2px}
@media(prefers-reduced-motion:reduce){#rg-feuille .rg-detail summary .ic{transition:none}}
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
/* lot V (ECARTS A6, A7) : dates courtes en lettres (« 25 déc. ») ; phrases avec majuscule et point */
const dateC=s=>{const m=/^(\d{4})-(\d\d)-(\d\d)/.exec(String(s||""));if(!m)return String(s||"");const d=new Date(+m[1],+m[2]-1,+m[3]);
  return d.toLocaleDateString("fr-FR",{day:"numeric",month:"short",year:d.getFullYear()!==new Date().getFullYear()?"numeric":undefined})};
const phr=t=>{t=String(t||"").trim();if(!t)return t;t=t[0].toUpperCase()+t.slice(1);return /[.!?…]$/.test(t)?t:t+"."};
const dbl=x=>{const D=window.DOUBLAGE||{},F=window.FIABILITE||{};if(x.vostfr&&!x.vf)return F.sans_vf||"";return (x.vf_type&&D[x.vf_type])||""};   /* lot I, n° 3 */
/* lot II (accord de jmorin) : pastille d'équipe, jamais à la place de la ligne Image ; rien pour « inconnu » */
const eqp=x=>{const q=x.equipe,F=window.FIABILITE||{};if(!q||!F["equipe_"+q.k])return "";
  const n=q.n?" · "+esc(String(F.equipe_sur||"").replace("{n}",q.n)):"";
  return `<p class="rg-eq${q.k==="a_verifier"?" rg-eq-amb":""}"><span class="rg-pst">${esc(F["equipe_"+q.k])}</span><small>${n.slice(3)}${q.explication?(n?" · ":"")+esc(q.explication):""}</small></p>`};
/* lot II (maquette « Versions et qualité ») : statut en mots ; « Conseillée » seul mot en laiton */
const statut=x=>x.possedee?"":x.edition&&!x.mieux?"Autre montage":"Possible";
/* B1 : une autre version n'est connue que par une ligne de texte (« 1080p · streaming · VF + VO ») : la fiche à cinq lignes prend les champs
   s'ils existent, sinon ce que la ligne dit ; ce qui manque est dit « Pas relevé » (jamais un tiret). */
const NR="Pas relevé";
function cinq(x){
  const T=String(x.texte||"").split(" · ").map(t=>t.trim()).filter(Boolean),pr=re=>{const i=T.findIndex(t=>re.test(t));return i<0?"":T.splice(i,1)[0]};
  const txt=v=>typeof v==="string"?v:"";
  const im=txt(x.image)||[pr(/\b(4K|2160p|1080p|720p|576p|480p|SD)\b/i),pr(/Dolby Vision|HDR/i)].filter(Boolean).join(" · ");
  const so=txt(x.son_seul)||txt(x.son)||pr(/Atmos|DTS|TrueHD|Dolby|\b[257]\.1\b|stéréo|AAC|AC-?3/i);
  const la=txt(x.langues)||pr(/\bVF|\bVO|fran[çc]ais|anglais|multi/i);
  const mo=txt(x.edition)||pr(/IMAX|version |montage|^Durée/i);
  const po=txt(x.taille_txt)||pr(/\d\s?(Go|Mo)\b/);
  return {image:im,son:so,langues:la,montage:mo,poids:po,reste:T.join(" · ")};
}
const fiche5=f=>`<dl><dt>Image</dt><dd>${esc(f.image||NR)}</dd><dt>Son</dt><dd>${esc(f.son||NR)}</dd><dt>Langues</dt><dd>${esc(f.langues||NR)}</dd><dt>Montage</dt><dd>${esc(f.montage||NR)}</dd><dt>Poids</dt><dd>${esc(f.poids||NR)}</dd></dl>`;
/* B2 : famille d'une autre version, d'après ce que sa ligne dit de son origine */
const FAM=[["disque","Copie intégrale du disque",/remux|copie int[ée]grale/i],["recompresse","Disque recompressé",/blu-?ray|bdrip|disque|dvd/i],["streaming","Streaming",/web|streaming/i],["autre","Autres",/./]];
const famille=x=>{const t=String(x.texte||"")+" "+String(x.source||"");return (FAM.find(f=>f[2].test(t))||FAM[3])[0]};
const conclusion=L=>L.some(x=>x.mieux)?"Mieux que la tienne.":L.every(x=>x.edition)?"Un autre montage, pas une meilleure image.":"Pas mieux que la tienne.";
let NA=0;
function carte(x,opt){
  opt=opt||{};
  if(!x.possedee){   /* B3 : ligne repliée (aria-expanded), une seule ouverte à la fois ; B7 : pastilles seulement quand la donnée existe */
    const titre=x.edition?x.edition+" (existe ailleurs)":"Meilleure version existante",f=cinq(x),id="rg-a"+(++NA);
    const psts=[opt.releve?`<span class="rg-pst">Relevée le ${esc(dateC(opt.releve).replace(/\.$/,""))}</span>`:"",x.source_sure===true?`<span class="rg-pst">Source sûre</span>`:""].filter(Boolean).join("");
    return `<div class="rg-v rg-autre"${opt.id?` id="${opt.id}"`:""}><button type="button" class="rg-rep" aria-expanded="false" aria-controls="${id}"><span><b>${esc(titre)}</b><small>${esc([statut(x),f.image].filter(Boolean).join(" · "))}</small></span>${IC("chevron-down")}</button>
      <div class="rg-rep-c" id="${id}" hidden>${fiche5(f)}${psts?`<p class="rg-psts">${psts}</p>`:""}${eqp(x)}<p class="rg-pied12">${esc([f.reste,x.etat].filter(Boolean).join(" · "))}</p>${x.ecart?`<p class="rg-ecart">${esc(x.ecart)}</p>`:""}</div></div>`}
  const titre=x.defaut?"Ta version":"Autre version chez toi";
  const sceau=x.edition?`<span class="rg-pst">${esc(x.edition.replace(/ \(.*$/,"").replace(/ · .*$/,""))}</span>`:"";
  /* lot II (n° 2) : fiche technique, toujours le même ordre ; B6 : poids, durée et emplacement dans le pied de 12 px, action dans le pied */
  const lignes=`<dl><dt>Image</dt><dd>${esc(x.image)||"Inconnue"}</dd>
      <dt>Son</dt><dd>${esc(x.son_seul||x.son)||"Inconnu"}</dd>
      <dt>Langues</dt><dd>${esc(x.langues||"Non indiquées")}${dbl(x)?`<small class="rg-dbl">${esc(dbl(x))}</small>`:""}</dd>
      <dt>Sous-titres</dt><dd>${esc(x.sous_titres||"Non indiqués")}</dd>
      ${x.chaine?`<dt>Chez toi</dt><dd>${esc(x.chaine)}</dd>`:""}
      <dt>Montage</dt><dd>${esc(x.edition||"Version cinéma")}</dd></dl>${eqp(x)}
      ${x.codec||x.chaine_detail?`<details class="rg-detail"><summary>Tout le détail ${IC("chevron-down")}</summary><dl>${x.codec?`<dt>Codec</dt><dd>${esc(x.codec)}</dd>`:""}${x.debit_txt?`<dt>Débit</dt><dd>${esc(x.debit_txt)}</dd>`:""}${x.chaine_detail?`<dt>Chaîne d'image</dt><dd>${esc(x.chaine_detail)}</dd>`:""}</dl></details>`:""}`;
  const pied=[x.taille_txt,x.duree_txt,x.etat].filter(Boolean).join(" · ");
  return `<div class="rg-v${x.defaut?" rg-def":""}"><p class="rg-sur">${esc(titre)}</p>${sceau?`<h4>${sceau}</h4>`:""}${lignes}${pied?`<p class="rg-pied12">${esc(pied)}</p>`:""}${x.ecart?`<p class="rg-ecart">${esc(x.ecart)}</p>`:""}${x.defaut&&opt.pied?opt.pied:""}</div>`;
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
  /* lot II (maquette, choix 1) : verdict en tête, « Ta version » d'abord, puis la version conseillée (carte à choisir), puis les autres */
  const ch=v.choix,pos=v.versions.filter(x=>x.possedee),ail=v.versions.filter(x=>!x.possedee);
  /* lot V (ECARTS A3) : une version déjà gardée à côté n'est pas redite « existe ailleurs » */
  const gm=(v.gardees||[]).map(g=>String((g.edition||"")+" "+(g.libelle||"")).toLowerCase());
  const ailF=ail.filter(x=>!(x.edition&&gm.some(g=>g.includes(x.edition.replace(/ \(.*$/,"").replace(/ · .*$/,"").toLowerCase()))));
  const sans=t=>{const r=String(t||"").replace(/^Tu gagnes\s*:?\s*/i,"");return r?r[0].toUpperCase()+r.slice(1):""};
  const V_=v.gardees&&v.gardees.length?["Deux versions gardées.","Les deux sont sur le disque : choisis celle à lire."]
    :ch?["Une meilleure version existe.",sans(ch.gagne)||"La station la conseille ; rien n'est pris sans ton accord."]
    :def.possedee&&def.allegee?["Version allégée.","Une meilleure est recherchée : la maison veut toujours l'original."]
    :def.possedee&&def.meilleure?["Tu as la meilleure version.","Aucune version relevée ne fait mieux que la tienne."]
    :ailF.some(x=>x.mieux)?["Une meilleure version existe ailleurs.","Elle n'est pas encore proposée au choix ; rien n'est pris sans ton accord."]:null;
  const voir=ch||ailF.some(x=>x.mieux);   /* lot V (ECARTS A4) : icône (jamais la couleur seule) et saut vers la version */
  h=(V_?`<div class="rg-verdict" aria-live="polite"><p class="rg-vt">${IC(V_[0].startsWith("Tu as")||V_[0].startsWith("Deux")?"circle-check":V_[0].startsWith("Version allégée")?"triangle-alert":"circle-arrow-up")}<span>${esc(V_[0])}</span></p><p>${esc(V_[1])}</p>${voir?`<button type="button" class="rg-voir" data-rg-voir>${ch?"Voir la version conseillée":"Voir cette version"} ${IC("chevron-down")}</button>`:""}</div>`:"")
    +`<div class="rg-grille"><div class="rg-g">`+h;
  const G=Array.isArray(v.gardees)?v.gardees.filter(x=>x&&typeof x==="object"):[];
  const nePlus=g&&g.etat==="sur_le_disque"&&g.peut_revenir?`<button type="button" class="rg-ne-plus" data-rg="ne-plus">${IC("trash-2")}<span>Ne plus garder sur le disque<small>La copie part dans la corbeille (14 jours), le film reste en streaming</small></span></button>`:"";
  const principale=pos.map(x=>carte(x,{pied:garderHTML(def,g,L)+nePlus})).join("")+actions(o,def,g,L,pos.some(x=>x.defaut));
  if(G.length){   /* B5 : deux versions gardées = onglets en tête, la même fiche dessous, « Lire cette version » en bouton */
    const nomG=x=>String(x.edition||x.libelle||"gardée à côté").replace(/ \(.*$/,"");
    h+=`<div class="rg-tabs" role="tablist" aria-label="Versions gardées"><button type="button" role="tab" id="rg-t0" aria-controls="rg-p0" aria-selected="true">Version principale</button>${G.map((x,i)=>`<button type="button" role="tab" id="rg-t${i+1}" aria-controls="rg-p${i+1}" aria-selected="false" tabindex="-1">Autre version : ${esc(nomG(x))}</button>`).join("")}</div>
      <div role="tabpanel" id="rg-p0" aria-labelledby="rg-t0">${principale}</div>`
      +G.map((x,i)=>`<div role="tabpanel" id="rg-p${i+1}" aria-labelledby="rg-t${i+1}" hidden><div class="rg-v rg-gardee"><p class="rg-sur">Autre version chez toi</p><dl>
      <dt>Image</dt><dd>${esc(x.image||"Inconnue")}</dd><dt>Son</dt><dd>${esc(x.son||"Inconnu")}</dd><dt>Langues</dt><dd>${esc(x.langues||"Non indiquées")}</dd><dt>Sous-titres</dt><dd>${esc(x.sous_titres||"Non indiqués")}</dd><dt>Montage</dt><dd>${esc(x.edition||x.libelle||"Version cinéma")}</dd></dl>
      <p class="rg-pied12">${esc([x.taille_txt,x.duree_txt,"Sur le disque"].filter(Boolean).join(" · "))}</p>
      <p class="rg-etat">Gardée à côté de ta meilleure version${x.depuis?`, depuis le ${esc(dateC(x.depuis).replace(/\.$/,""))}`:""}.</p>
      <button type="button" class="rg-lire" data-rg-gardee="${esc(x.id)}">${IC("play")}Lire cette version</button></div></div>`).join("");
  }else h+=principale;
  h+=`</div><div class="rg-d">`;
  if(ch)h+=`<div id="rg-conseillee"><p class="rg-sur rg-sur-l">Conseillée</p>${carteChoix(ch,true)}</div>`;
  {const rl=v.existante&&v.existante.releve,un=(x,i)=>carte(x,{releve:rl,id:i?"":"rg-ail0"});
   if(ailF.length>1){   /* B2 : familles avec leur conclusion, dès qu'il y a plus d'une autre version */
     let i=0;for(const [k,nom] of FAM){const L=ailF.filter(x=>famille(x)===k);if(!L.length)continue;
       h+=`<div class="rg-fam"><h4>${esc(nom)}</h4><p>${esc(conclusion(L))}</p></div>`+L.map(x=>un(x,i++)).join("")}
   }else h+=ailF.map(un).join("")}
  if(v.existante&&v.existante.connue===false&&!ailF.length&&!ch&&!(v.gardees||[]).length)h+=`<p class="rg-pied">Le relevé des versions qui existent ailleurs n'est pas encore disponible pour ce film.</p>`;
  else if(v.existante&&v.existante.releve)h+=`<p class="rg-pied">Versions existantes relevées le ${esc(dateC(v.existante.releve).replace(/\.$/,""))}.${ch?" Rien n'est téléchargé sans ton accord.":" Rien à décider pour l'instant."}</p>`;
  else if(!ch)h+=`<p class="rg-pied">Rien à décider pour l'instant.</p>`;   /* B8 : toujours dit */
  if(v.retour&&v.retour.deux)h+=`<p class="rg-etat rg-deux">${IC("circle-check")} ${esc(phr(v.retour.message||"Ton ancienne version est gardée à côté : les deux sont là."))}</p>`;   /* lot E : pas de « Revenir » */
  if(v.retour&&v.retour.possible){const R=v.retour;   /* lot D : film remplacé depuis moins de 30 jours */
    h+=`<div class="rg-v rg-retour"><h4>${IC("rotate-ccw")} Ta version d'avant</h4><p class="rg-etat">${esc(R.texte||"")}${R.actuelle?` Ta version actuelle : ${esc(R.actuelle)}.`:""}</p>${R.gagne?`<p class="rg-gagne">${esc(R.gagne)}</p>`:""}<p class="rg-perd${R.perte&&R.perte.elements&&R.perte.elements.length?" rg-perd-oui":""}">${IC("triangle-alert")}<span>${esc((R.perte&&R.perte.ligne)||"")}</span></p>
      <div class="rg-acts"><button type="button" data-choix="revenir" data-cle="${esc(R.cle)}" data-ticket="${esc(R.ticket)}" data-perd="${esc([R.gagne,(R.perte&&R.perte.ligne)||""].filter(Boolean).join("\n"))}"${R.demande?" disabled":""}>${IC("rotate-ccw")}<span>Revenir à ma version d'avant<small>${R.demande?"Demandé : la station s'en occupe.":esc(R.jusque||"possible 30 jours après le changement")}</small></span></button></div></div>`}
  h+=`</div></div>`;
  if(!pos.some(x=>x.defaut))h+=nePlus;
  c.innerHTML=h;brancher(c,o,def,g,L);
  /* B3 : une seule ligne ouverte à la fois */
  const reps=[...c.querySelectorAll(".rg-rep")],ouvrirRep=(b,oui)=>{b.setAttribute("aria-expanded",String(oui));const z=c.querySelector("#"+b.getAttribute("aria-controls"));if(z)z.hidden=!oui};
  reps.forEach(b=>b.addEventListener("click",()=>{const oui=b.getAttribute("aria-expanded")!=="true";reps.forEach(x=>ouvrirRep(x,false));ouvrirRep(b,oui)}));
  /* B5 : onglets (toucher, flèches gauche et droite) */
  const tabs=[...c.querySelectorAll('.rg-tabs [role="tab"]')],choisirTab=t=>{tabs.forEach(x=>{const oui=x===t;x.setAttribute("aria-selected",String(oui));x.tabIndex=oui?0:-1;const z=c.querySelector("#"+x.getAttribute("aria-controls"));if(z)z.hidden=!oui})};
  tabs.forEach((t,i)=>{t.addEventListener("click",()=>choisirTab(t));t.addEventListener("keydown",e=>{if(e.key!=="ArrowRight"&&e.key!=="ArrowLeft")return;e.preventDefault();const n=tabs[(i+(e.key==="ArrowRight"?1:tabs.length-1))%tabs.length];choisirTab(n);n.focus()})});
  const vo=c.querySelector("[data-rg-voir]");if(vo)vo.onclick=()=>{const z=c.querySelector("#rg-conseillee")||c.querySelector("#rg-ail0");const zb=z&&z.querySelector(".rg-rep");if(zb&&zb.getAttribute("aria-expanded")!=="true")zb.click();if(z)z.scrollIntoView({block:"start",behavior:matchMedia("(prefers-reduced-motion: reduce)").matches?"auto":"smooth"})};
  c.querySelectorAll("[data-rg-gardee]").forEach(b=>b.addEventListener("click",()=>{const x=(v.gardees||[]).find(y=>y.id===b.dataset.rgGardee);
    if(x&&window.versionGardee){c.closest("dialog").close();window.versionGardee({type:"movie",tmdb:+o.tmdb,titre:o.titre||o.title||""},x)}}));   /* lot E */
}
function garderHTML(def,g,L){   /* B6 : dans le pied de « Ta version » */
  if(g&&g.dans_mediatheque&&g.eligible&&(g.etat==="aucun"||g.etat==="refuse"||g.etat==="echec_definitif")){
    const pris=(def&&def.taille_txt)||g.taille_txt||"";
    const libre=L&&L.proposition&&L.proposition.reste_apres_go!=null?"il restera "+go(L.proposition.reste_apres_go):(g.place_txt?"place libre "+g.place_txt:"");
    return g.place_suffisante===false
      ?`<p class="rg-pied">Garder sur le disque : place insuffisante pour ce film aujourd'hui${g.place_txt?" ("+esc(g.place_txt)+" libres)":""}.</p>`
      :`<div class="rg-acts"><button type="button" data-rg="garder">${IC("hard-drive")}<span>Garder sur le disque<small>${esc([pris?"prend "+pris:"",libre].filter(Boolean).join(" · ")||"copie à l'identique, vérifiée")}</small></span></button></div>`;
  }
  if(g&&g.etat&&g.etat!=="aucun"&&g.libelle)return `<p class="rg-pied">${IC("hard-drive")} ${esc(g.libelle)}</p>`;
  return "";
}
function actions(o,def,g,L,sansGarder){
  const el=$("#f-options");
  const tv=el&&el.querySelector(".tv-bt.tv-lire"),tel=el&&el.querySelector('#tel-film [data-t="ici-orig"],#tel-film [data-t="vlc"]');
  const telDl=el&&el.querySelector('#tel-film [data-t="vlc"],#tel-film [data-t="dl-orig"],#tel-film [data-t="infuse"]');
  let h=`<div class="rg-acts">`;
  if(tv||tel)h+=`<button type="button" class="rg-prim" data-rg="regarder">${IC(tv?"tv":"play")}<span>Regarder<small>${tv?"Sur la TV, en meilleure qualité":"Sur cet appareil, fichier original"}</small></span></button>`;
  if(!sansGarder)h+=garderHTML(def,g,L).replace(/<div class="rg-acts">|<\/div>/g,"");
  if(telDl&&def&&def.taille_go){
    const min=Math.max(1,Math.round(def.taille_go*1000/25/60));   // hypothèse : environ 25 Mo/s sur le Wi-Fi de la maison
    h+=`<button type="button" data-rg="telecharger">${IC("download")}<span>Télécharger sur cet appareil<small>Fichier original, ${esc(def.taille_txt)} · environ ${min<60?min+" min":Math.floor(min/60)+" h"+(min%60?" "+String(min%60).padStart(2,"0"):"")} à la maison · s'ouvre dans ton lecteur vidéo</small></span></button>`;
  }
  return h+`</div>`;
}
function brancher(c,o,def,g,L){
  c.querySelectorAll("[data-rg]").forEach(b=>b.addEventListener("click",async()=>{
    const a=b.dataset.rg,dl=c.closest("dialog");
    /* lot Versions (26/12) : ces deux boutons parlent de la version principale : elle devient la version lue si une autre était retenue */
    if((a==="regarder"||a==="telecharger")&&window.versionsIci)await window.versionsIci.principale(o);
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
  if(!s){s=document.createElement("section");s.id="s-choisir";const ap=document.getElementById("s-encours");if(ap&&acc.contains(ap))ap.after(s);else acc.prepend(s)}
  const sans=(t,d)=>{const r=String(t||"").replace(new RegExp("^"+d+"\\s*:?\\s*","i"),"");return r?r[0].toUpperCase()+r.slice(1):r};
  const cote=(t,x)=>`<dt>${t}</dt><dd>${esc([x.texte||[x.image,x.son].filter(Boolean).join(" · "),x.edition,x.taille_go?go(x.taille_go):""].filter(Boolean).join(" · "))}</dd>`;
  /* pwa-suite-20261224 (vitrine, revue n° 5) : sur l'accueil, une ligne compacte par film ; le détail et la décision dans une feuille */
  CH=F;
  s.innerHTML=`<h2>À choisir<span class="n"> ${F.length}</span></h2>`
    +F.map((x,i)=>`${i===2?`<details class="rg-plus"><summary style="min-height:44px;display:flex;align-items:center;color:var(--laiton-txt,var(--laiton));cursor:pointer">Voir les ${F.length-2} autres</summary>`:""}<button type="button" class="rg-cl" data-choix-ouvrir="${i}"><span><b>${esc(x.titre)}${x.annee?" ("+esc(x.annee)+")":""}</b><small>${x.autre?"Remux ou "+esc(x.autre.edition||"autre édition")+" : à toi de trancher":"Une autre version existe : à toi de trancher"}</small></span>${IC("chevron-right")}</button>`).join("")+(F.length>2?"</details>":"");
}
let CH=[];
function carteChoix(x,dansFeuille){
  const sans=(t,d)=>{const r=String(t||"").replace(new RegExp("^"+d+"\\s*:?\\s*","i"),"");return r?r[0].toUpperCase()+r.slice(1):r};
  const ligne=v=>esc([v.texte||[v.image,v.son].filter(Boolean).join(" · "),v.edition,v.taille_go?go(v.taille_go):"",v.debit_mbits?String(Math.round(v.debit_mbits)).replace(".",",")+" Mb/s":""].filter(Boolean).join(" · "));
  const cote=(t,v)=>`<dt>${t}</dt><dd>${ligne(v)}</dd>`;
  const gp=(g,p)=>`${g?`<dt>Tu gagnes</dt><dd>${esc(sans(g,"Tu gagnes"))}</dd>`:""}`;   /* lot D : la perte a sa propre ligne, toujours affichée */
  const pl=v=>{const P=v&&v.perte;const t=P&&P.ligne||"Ce que tu perdrais n'est pas indiqué par la station : ne prends pas à l'aveugle.";
    const st=v&&v.a_confirmer?`<p class="rg-perd rg-perd-oui rg-a-conf">${IC("triangle-alert")}<span>À confirmer : ${esc(v.confirmer||t)}</span></p>`:"";
    const rv=v&&v.a_revoir?`<p class="rg-etat rg-a-revoir">${esc(v.a_revoir)}</p>`:"";
    return `${rv}<p class="rg-perd${P&&P.elements&&P.elements.length?" rg-perd-oui":""}">${IC("triangle-alert")}<span>${esc(t)}</span></p>${st}`};
  const dp=v=>` data-perd="${esc([(v&&v.perte&&v.perte.ligne)||"Ce que tu perdrais n'est pas indiqué par la station.",v&&v.confirmer&&!(v.perte&&v.perte.ligne||"").includes(v.confirmer)?v.confirmer:""].filter(Boolean).join("\n"))}"`;
  /* lot E (station 2d23f96) : « Garder les deux », conseillé quand la perte est une édition ou la VF ; la place prise est dite avant de confirmer */
  const cons=v=>!!(v&&v.garder_les_deux&&((v.pertes||[]).some(k=>/^(imax|longue|cinema|edition|vf)$/.test(k))||/édition|française|\bVF\b/.test((v.perte&&v.perte.ligne)||"")));
  const deux=v=>{const G=v&&v.garder_les_deux;if(!G||!G.possible)return "";const c_=cons(v);
    return `<button type="button"${c_?' class="rg-prim"':""} data-choix="garder_les_deux" data-cle="${esc(v.cle)}" data-perd="${esc([G.explication,G.place].filter(Boolean).join("\n"))}">${IC("hard-drive")}<span>${c_?"Conseillé : ":""}${esc(G.libelle||"Garder les deux")}<small>${esc(G.place||"")}</small></span></button>`};
  const garder=`<button type="button" data-choix="garder" data-cle="${esc(x.cle)}">${IC("check")}<span>Garder la mienne<small>On ne te le redemandera pas pour cette version</small></span></button>`;
  if(x.autre){   /* pwa-suite-20261224 : face à face, le remux par défaut, l'autre édition à côté avec son débit ; trois actions */
    const F=x.face_a_face||{};
    return `<div class="rg-v">${dansFeuille?"":`<h4>${esc(x.titre)}${x.annee?" ("+esc(x.annee)+")":""}</h4>`}<dl>${cote("Ta version",x.possede)}</dl>
      <div class="rg-ff"><div class="rg-ff-c rg-def"><b>${IC("star")} Par défaut : ${esc(x.candidate.edition||"remux du disque")}</b><p>${esc(F.defaut||ligne(x.candidate))}</p><dl>${cote("Version",x.candidate)}${gp(x.gagne,x.perd)}</dl>${pl(x)}</div>
        <div class="rg-ff-c"><b>À côté : ${esc(x.autre.edition||"autre édition")}</b><p>${esc(F.autre||ligne(x.autre))}</p><dl>${cote("Version",x.autre)}${gp(x.autre.gagne,x.autre.perd)}</dl>${pl(x.autre)}</div></div>
      ${x.autre.raison||x.raison?`<p class="rg-etat">${esc(x.autre.raison||x.raison)}</p>`:""}
      <div class="rg-acts" style="margin:12px 0 0">${cons(x)?deux(x):""}<button type="button"${cons(x)?"":' class="rg-prim"'} data-choix="prendre" data-cle="${esc(x.cle)}"${dp(x)}>${IC("circle-arrow-up")}<span>Prendre le ${esc(x.candidate.edition||"remux")}<small>${esc(ligne(x.candidate))} · la tienne va dans la corbeille (14 jours)</small></span></button>
      <button type="button" data-choix="prendre" data-cle="${esc(x.autre.cle)}"${dp(x.autre)}>${IC("circle-arrow-up")}<span>Prendre la version ${esc(x.autre.edition||"autre")}<small>${esc(ligne(x.autre))}</small></span></button>
      ${cons(x)?"":deux(x)}${deux(x.autre)}${garder}</div></div>`}
  return `<div class="rg-v">${dansFeuille?"":`<h4>${esc(x.titre)}${x.annee?" ("+esc(x.annee)+")":""}</h4>`}<dl>${cote("Ta version",x.possede)}${cote("L'autre",x.candidate)}
      ${gp(x.gagne,x.perd)}</dl>${pl(x)}${x.raison?`<p class="rg-etat">${esc(x.raison)}</p>`:""}
      <div class="rg-acts" style="margin:12px 0 0">${cons(x)?deux(x):""}<button type="button"${cons(x)?"":' class="rg-prim"'} data-choix="prendre" data-cle="${esc(x.cle)}"${dp(x)}>${IC("circle-arrow-up")}<span>Prendre l'autre version<small>La tienne va dans la corbeille (14 jours)</small></span></button>
      ${cons(x)?"":deux(x)}${garder}</div></div>`;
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
  if(b.dataset.choix==="prendre"&&!await window.confirmerFeuille("Prendre quand même ?",(b.dataset.perd||"Ce que tu perdrais n'est pas indiqué par la station.")+"\nElle sera prise aux heures creuses ; ta version actuelle ira dans la corbeille (14 jours), récupérable.","Prendre"))return;   /* lot II (choix 3) : « Tu perds » une seule fois */   /* lot D : la perte d'abord */
  if(b.dataset.choix==="garder_les_deux"&&!await window.confirmerFeuille("Garder les deux",(b.dataset.perd||"")+"\nLa station prend la nouvelle version aux heures creuses et garde la tienne à côté : rien ne part à la corbeille.","Garder les deux"))return;   /* lot E */
  if(b.dataset.choix==="revenir"&&!await window.confirmerFeuille("Revenir à ma version d'avant",(b.dataset.perd||"")+"\nLa station remet ton ancienne version (de la corbeille) et range l'actuelle dans la corbeille (14 jours).","Revenir"))return;
  b.disabled=true;
  let d;try{const r=await fetch("/w/a-choisir/decision",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify({cle:b.dataset.cle,decision:b.dataset.choix,ticket:b.dataset.ticket||undefined,confirme_perte:b.dataset.choix==="prendre"?true:undefined})});d=await r.json().catch(()=>({}))}
  catch(e){d={ok:false,message:"La station ne répond pas : réessaie dans un moment."}}
  if(typeof msg==="function")msg(d.message||(d.ok?"C'est noté.":"Choix non enregistré."));
  b.disabled=false;if(d.ok){const vt=b.closest("#rg-feuille")&&document.querySelector("#rg-feuille .rg-vt");if(vt){vt.textContent="C'est noté.";const z=document.getElementById("rg-conseillee");if(z)z.remove()}
    const dl=b.closest("dialog#rg-choix");if(dl)dl.close();choix();if(b.dataset.choix==="revenir"){b.disabled=true;b.querySelector("small").textContent="Demandé : la station s'en occupe."}}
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
  if(!s){s=document.createElement("section");s.id="s-vient";const ap=[document.getElementById("s-choisir"),document.getElementById("s-encours")].find(x=>x&&acc.contains(x));if(ap)ap.after(s);else acc.prepend(s)}
  const ligne=(x,i)=>{const quoi=x.genre==="tv"||x.saison?`Saison ${esc(x.saison||"")}${x.saison_complete?" complète":x.episodes?" · "+esc(Array.isArray(x.episodes)?x.episodes.length+" épisode"+(x.episodes.length>1?"s":""):x.episodes):""}`:(x.annee?esc(x.annee):"");
    const q=String(x.qualite||"").replace(/\s*\(annoncé dans le nom\)/,"");
    const paru=/^[^\s]+\.[^\s]+\.[^\s]+$/.test(String(x.paru||""))?"":x.paru;   // pwa-suite-20261224 : jamais un nom de fichier brut à l'écran (déborde, jargon)
    const p=[paru?"Paru "+esc(paru):"",q?esc(q)+(/annoncé dans le nom/.test(x.qualite||"")?" (annoncé)":""):"",x.taille_go?go(x.taille_go):"",x.francais===true?"en français":x.francais===false?"pas en français":""].filter(Boolean).join(" · ");
    const pq=(x.pourquoi||[]).map(r=>RAISON[r]||r).filter(Boolean).join(" · ");
    const ouvrable=x.tmdb&&x.genre!=="tv";
    return `<div class="rg-v"><h4>${esc(x.titre)}${quoi?` <small style="color:var(--t2);font-weight:400">${quoi}</small>`:""}${x.tres_demande?` <span class="rg-pst">Très demandé</span>`:""}</h4>${pq?`<p class="rg-etat" style="color:var(--laiton)">${esc(pq)}</p>`:""}${x.gain_txt?`<p class="rg-etat">${esc(x.gain_txt)}</p>`:""}<p class="rg-etat">${p}</p><p class="rg-etat">${esc(OUI[x.prenable]||"")}</p>
      ${ouvrable?`<div class="rg-acts" style="margin:10px 0 0"><button type="button" data-vient="${i}">${IC("clapperboard")}<span>Regarder / Versions et qualité<small>Ouvre la fiche : rien n'est pris sans ton choix</small></span></button></div>`:""}</div>`};
  s.innerHTML=`<h2>Vient de sortir<span class="n">${VS.length}</span></h2><p class="sous">Réellement paru ces 7 derniers jours, d'abord ce que tu attends.</p>`
    +VS.map((x,i)=>(i===3?`<details class="rg-plus"><summary style="min-height:44px;display:flex;align-items:center;color:var(--laiton);cursor:pointer">Voir les ${VS.length-3} autres</summary>`:"")+ligne(x,i)).join("")+(VS.length>3?"</details>":"");
}
document.addEventListener("click",ev=>{const b=ev.target.closest("[data-vient]");if(!b)return;const x=VS[+b.dataset.vient];
  if(x&&typeof ouvrirFiche==="function")ouvrirFiche({type:"movie",tmdb:+x.tmdb,titre:x.titre,annee:x.annee,_m:"vient"})});
setTimeout(vient,1700);

/* ---------- lot 1 : lien de streaming périmé d'une SAISON, avec « Garder la saison sur le disque » (clé saison:… de la veille des liens) ---------- */
const cg=window.carteGarder;
if(typeof cg==="function")window.carteGarder=function(el,o,d){
  cg.apply(this,arguments);
  try{if(!o||o.type!=="tv"||!d||d.saison==null||d.refuse||enf())return;alerteSaison(el,o,d.saison)}catch(e){}
};
async function alerteSaison(el,o,saison){
  const v=await fetch(`/w/regarder/versions?type=tv&tmdb=${encodeURIComponent(o.tmdb)}&saison=${encodeURIComponent(saison)}`,{credentials:"same-origin"})
    .then(r=>r.ok?r.json():null).catch(()=>null);
  const z=el&&el.querySelector(".saisons");if(!z)return;
  let al=el.querySelector(".rg-lien-saison");
  const L=v&&v.ok&&v.lien;const mort=L&&(L.etat==="a-renouveler"||L.etat==="introuvable");
  if(!mort){if(al)al.remove();return}
  if(!al){al=document.createElement("div");al.className="rg-alerte rg-lien-saison";al.setAttribute("role","status");z.insertAdjacentElement("afterend",al)}
  const p=L.proposition||{};
  const n=v.episodes_morts?` (${v.episodes_morts} épisode${v.episodes_morts>1?"s":""} sur ${v.episodes})`:"";
  al.innerHTML=`<b>${L.etat==="introuvable"?"Le lien de streaming de la saison "+saison+" est perdu":"Le lien de streaming de la saison "+saison+" est à renouveler"}${esc(n)}</b>${esc(L.message||"La station s'en occupe toute seule.")}`
    +(p.possible!==false?`<div class="rg-acts" style="margin:10px 0 0"><button type="button" data-rg-garder-saison>${IC("hard-drive")}<span>Garder la saison ${saison} sur le disque<small>${esc(p.texte||"La station vérifie la place avant de copier")}${p.besoin_go!=null?" · prend "+go(p.besoin_go):""}${p.reste_apres_go!=null?" · il restera "+go(p.reste_apres_go):""}</small></span></button></div>`
      :(p.texte?`<br>${esc(p.texte)} (place insuffisante pour l'instant)`:""));
  const bg=al.querySelector("[data-rg-garder-saison]");
  if(bg)bg.onclick=async()=>{
    const t=[p.besoin_go!=null?"Place prise : "+go(p.besoin_go)+(p.disque?" sur le disque "+p.disque:"")+".":"",p.reste_apres_go!=null?"Il restera "+go(p.reste_apres_go)+".":"",
      "Copie à l'identique, vérifiée ; la saison ne dépendra plus du lien de streaming."].filter(Boolean).join("\n");
    if(!await window.confirmerFeuille("Garder la saison "+saison+" sur le disque",t,"Garder"))return;
    bg.disabled=true;
    try{const r=await fetch("/w/garder-local",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},
        body:JSON.stringify({type:"tv",tmdb:+o.tmdb,saison:+saison,action:"garder",profil:typeof profil==="string"?profil:"parent",origine:"8480"})});
      const d=await r.json().catch(()=>({}));if(typeof msg==="function")msg(d.message||(d.ok?"Copie demandée : elle se fera à un moment calme.":"La copie n'a pas pu être demandée pour l'instant."));
    }catch(e){if(typeof msg==="function")msg("La station ne répond pas : réessaie dans un moment.")}
    bg.disabled=false;
  };
}

})();
