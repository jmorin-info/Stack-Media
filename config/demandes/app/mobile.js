/* Bloc « Sur ce téléphone » de la fiche (film et épisode déjà dans la médiathèque) : lot 4 de pwa-20261222 ; module serveur mobile.py.
   1. Regarder ici (HLS à la volée)  2. Ouvrir dans VLC / Infuse (fichier original, Range)  3. Télécharger : original (pleine qualité) ou « version allégée ». pwa-qualite-20261223 : nom unique
   Réutilise les fonctions de la page ($, esc, ic, msg, profil) ; aucune interaction avec Kodi. */
"use strict";
(function(){
const css=`
.tel{font-size:1rem;color:var(--txt)}
.tel h4{text-transform:none;letter-spacing:0;font-size:16px;color:var(--txt)}.tel h4 small{flex-basis:100%;text-transform:none;letter-spacing:0;font-size:14px}
.ep-det .tel{margin-left:-44px;margin-top:6px}
.tel .bts>[data-t="supprimer"]{flex:0 0 56px}
.tel .rang{display:flex;flex-direction:column;gap:8px;padding-top:8px;border-top:1px solid var(--line)}
.tel .rang:first-of-type{border-top:0;padding-top:2px}
.tel .rang>b{font-weight:650;font-size:14px;display:flex;gap:8px;align-items:center}
.tel .bts{display:flex;flex-wrap:wrap;gap:8px}.tel .bts>*{flex:1 1 140px}
.tel a.bt,.tel button{display:inline-flex;align-items:center;justify-content:center;gap:8px;min-height:44px;padding:8px 12px;border-radius:12px;border:1px solid var(--line);background:var(--card);color:var(--txt);font:inherit;font-weight:600;text-decoration:none;cursor:pointer;text-align:center}
.tel a.bt:hover,.tel button:hover:not(:disabled){border-color:#D4A54A88}
.tel button.prim{background:var(--accent);color:var(--accent-txt);border-color:var(--accent)}
.tel .n{color:var(--dim);font-size:14px;margin:0}
.tel .alerte{color:var(--warn)}
.tel .barre{height:6px;border-radius:3px;background:var(--line);overflow:hidden}.tel .barre i{display:block;height:100%;background:var(--accent);transition:width .6s}
.tel .vide{display:none}
#f-haut.joue video{width:100%;max-height:60vh;background:#000;border-radius:12px}
.tel .tete{display:flex;gap:8px}.tel .tete>*{flex:1 1 0;min-width:0}
.tel a.bt.prim{background:var(--accent);color:var(--accent-txt);border-color:var(--accent)}
.tel details.plus{border-top:1px solid var(--line);padding-top:8px}.tel details.plus>summary{cursor:pointer;color:var(--accent);font-weight:600;font-size:14px;min-height:36px;display:flex;align-items:center;gap:6px}
.tel details.plus[open]>summary{margin-bottom:6px}.tel details.plus .rang:first-of-type{border-top:0}
.tel .ios{border-left:3px solid var(--accent);padding:4px 0 4px 10px}
.ep .bt [data-tel-ep]{color:var(--accent)}
.tel-saison .liste{display:flex;flex-direction:column;gap:6px}.tel-saison .liste a.bt{justify-content:space-between}
/* pwa-vlc-20261222 : CAUSE PRINCIPALE des « VLC ne marche pas » depuis le 22/12 16:34 : la zone d'appui élargie des boutons « .plus »
   (page.html, lot 6 : .plus::after en position absolue) s'appliquait aussi au repli « Autres choix » (details.plus) : un calque invisible
   couvrait tout le repli ouvert, et les touchers sur VLC, Infuse, Télécharger dans VLC, Fichier original n'atteignaient aucun bouton. */
details.plus::after{content:none}
/* pwa-vlc-20261222 : résultat du contrôle avant VLC, ligne « Pourquoi ça n'a pas marché ? » (jetons de couleur seulement : thèmes clair et sombre) */
.tel .vlc-res{display:flex;flex-direction:column;gap:8px;padding:10px 0 4px 12px;border-left:3px solid var(--ok)}
.tel .vlc-res.att{border-left-color:var(--warn)}.tel .vlc-res.bad{border-left-color:var(--bad)}
.tel .vlc-res>b{display:flex;gap:8px;align-items:center;font-weight:650}
.tel .pourquoi{background:none;border:0;min-height:44px;padding:0;color:var(--dim);font-size:14px;font-weight:500;text-decoration:underline;justify-content:flex-start}
.vlc-diag .e{padding:10px 0;border-top:1px solid var(--line)}.vlc-diag .e:first-child{border-top:0}
.vlc-diag .e b{display:block}.vlc-diag .n{color:var(--dim);font-size:14px;margin:2px 0}.vlc-diag .bad{color:var(--bad)}.vlc-diag .ok{color:var(--ok)}
`;
const st=document.createElement("style");st.textContent=css;document.head.appendChild(st);

const ios=/iPhone|iPad|iPod/.test(navigator.userAgent)||(navigator.platform==="MacIntel"&&navigator.maxTouchPoints>1);
const android=/Android/.test(navigator.userAgent);
const absu=p=>location.origin+p;
const hls=()=>!!document.createElement("video").canPlayType("application/vnd.apple.mpegurl");
const J=async(u,corps)=>{
  const r=await fetch(u,corps?{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify(corps)}:{credentials:"same-origin"});
  return r.json();
};
const dur=s=>s>=3600?`${Math.floor(s/3600)} h ${String(Math.floor(s%3600/60)).padStart(2,"0")}`:s>=60?`${Math.round(s/60)} min`:`${s} s`;
/* pwa-telechargement-20261222 : PWA ouverte depuis l'écran d'accueil (iOS « standalone ») : iOS n'y gère pas bien les téléchargements ;
   les liens s'ouvrent alors dans une fenêtre Safari (target=_blank), et « Copier le lien » reste proposé. */
const autonome=navigator.standalone===true||(window.matchMedia&&matchMedia("(display-mode: standalone)").matches);
const LOURD=4e9;   // au-delà : rappel de la place libre (pwa-flux-20261223 : plus jamais de version allégée par défaut)
const lisibleIos=ext=>["mp4","m4v","mov"].includes(String(ext||"").toLowerCase());
/* pwa-flux-20261223 : règle de jmorin « jamais de version allégée, toujours la meilleure qualité » : l'ORIGINAL est proposé en premier partout ;
   la version allégée (MP4 1080p) reste possible, seulement sous « Autres choix », jamais présélectionnée.
   Safari lit l'original tel quel s'il est en MP4 / M4V / MOV avec une vidéo H.264 ou HEVC : « Regarder ici » sert alors le fichier original
   (sans conversion) ; sinon (MKV, AVI, TrueHD…) « Regarder ici » passe par la conversion à la volée et VLC (original) est proposé en premier. */
const directSafari=d=>{const o=d.original||{},v=String((d.ici||{}).video||"").toLowerCase();return lisibleIos(o.ext)&&/^(h264|hevc)\b/.test(v)};
function lienDl(url,html,cls){   // vrai lien (geste de l'utilisateur) : Safari demande « Télécharger », le fichier va dans Fichiers > Téléchargements
  return ios&&autonome?`<a class="bt${cls?" "+cls:""}" href="${esc(url)}" target="_blank" rel="noopener">${html}</a>`:`<a class="bt${cls?" "+cls:""}" href="${esc(url)}" download>${html}</a>`;
}
/* pwa-vlc-20261222 : adresse remise à VLC / Infuse. Page ouverte en https://10.0.0.10:8484 (maison) : VLC et Infuse ne connaissent pas
   forcément l'autorité de la maison installée dans iOS ; on leur donne la même ressource en http://10.0.0.10:8480 (réseau de la maison).
   Par Tailscale (certificat public) ou en http, l'origine de la page est gardée telle quelle : jamais l'adresse de la maison hors de la maison. */
const absVlc=p=>{const h=location.hostname;return location.protocol==="https:"&&(h==="10.0.0.10"||h==="media.maison")?`http://${h}:8480${p}`:location.origin+p};
window.absVlc=absVlc;
/* pwa-suite-20261224 (cohérence, constat 4) : sous-titres français externes passés au lecteur (paramètre sub), seulement si la règle les veut */
const vlcUrl=(a,srt)=>ios?`vlc-x-callback://x-callback-url/stream?url=${encodeURIComponent(a)}`+(srt?`&sub=${encodeURIComponent(srt)}`:""):android?`intent:${a}#Intent;package=org.videolan.vlc;type=video/*;end`:`vlc://${a}`;
const infuseUrl=(a,srt,nom)=>`infuse://x-callback-url/play?url=${encodeURIComponent(a)}`+(nom?`&filename=${encodeURIComponent(nom)}`:"")+(srt?`&sub=${encodeURIComponent(srt)}`:"");
const conseilDebit=m=>!m?"":m<=8?"passe aussi en 4G":m<=20?"bonne 4G, 5G ou Wi-Fi":m<=40?"Wi-Fi conseillé":"Wi-Fi rapide conseillé, ou télécharge-le dans VLC pour le regarder hors connexion";   // pwa-flux-20261223 : information neutre
const vlcDl=(lien,nom)=>`vlc-x-callback://x-callback-url/download?url=${encodeURIComponent(absVlc(lien))}&filename=${encodeURIComponent(nom||"")}`;
function consigneIos(){
  if(!ios)return "";
  return `<p class="n ios">${autonome?"iPhone : le lien s'ouvre dans une fenêtre Safari, touche « Télécharger ». Si rien ne se passe : « Copier le lien », puis colle-le dans Safari. ":"iPhone : Safari demande « Télécharger », le fichier arrive dans Fichiers › Téléchargements. "}MP4 : lecture dans Fichiers (ou « Enregistrer la vidéo » dans Photos). MKV : seul VLC le lit, d'où « Télécharger dans VLC ».</p>`;
}

function liensApps(lien){   // pwa-vlc-20261222 : un toucher = contrôle (fichier, débit, connexion), puis le vrai bouton « Ouvrir dans VLC »
  return `<button type="button" data-t="vlc">${ic("play")} VLC</button>${ios?`<button type="button" data-t="infuse">${ic("play")} Infuse</button>`:`<button type="button" data-t="copier" data-l="${esc(absVlc(lien))}">${ic("file-down")} Copier le lien</button>`}`;
}

/* pwa-suite-20261224 : toujours l'original ; taille et durée estimée dites ; trop lourd pour la connexion vue : le dire, proposer le Wi-Fi */
function estimation(oct,saison){
  if(!oct)return "";
  const go=oct/1e9,min=Math.max(1,Math.round(oct/25e6/60));   // hypothèse : environ 25 Mo/s sur le Wi-Fi de la maison
  const t=min<60?min+" min":Math.floor(min/60)+" h"+(min%60?" "+String(min%60).padStart(2,"0"):"");
  const cx=navigator.connection||{},mobile=cx.type==="cellular"||(cx.effectiveType&&cx.effectiveType!=="4g")||cx.saveData;
  let p=`${saison?"Saison entière : fichiers originaux, ":"Fichier original de "}${String(Math.round(go*10)/10).replace(".",",")} Go, environ ${t} en Wi-Fi à la maison.`;
  if(mobile&&go>1)p+=" Tu sembles être en données mobiles : c'est lourd pour cette connexion, mieux vaut le prendre plus tard en Wi-Fi.";
  else if(go>LOURD/1e9)p+=" Hors de la maison, c'est long : mieux vaut le prendre en Wi-Fi.";
  return p;
}
function travailHtml(m){
  const T=m.travail;
  if(!T)return `<button type="button" data-t="convertir"${m.possible&&!m.quota_plein?"":" disabled"}>${ic("smartphone")} Préparer une version allégée (${esc(m.taille_est_txt)})</button>
    <p class="n" style="flex-basis:100%">${m.possible?(m.quota_plein?"Dossier plein (100 Go) : réessaie après la purge.":`Qualité réduite (MP4 1080p, son stéréo, sous-titres FR) : seulement si la place ou la connexion manquent. Préparée sur la station${m.conv_min?` (environ ${dur(m.conv_min*60)} si personne n'attend)`:""}, jamais sans ta demande.`):"Conversion impossible pour ce fichier."}</p>`;
  if(T.etat==="pret")return `${lienDl(T.lien+"?dl=1",`${ic("download")} Télécharger la version allégée (${esc(T.taille_txt||"")})`)}
    ${ios&&autonome?`<button type="button" data-t="copier" data-l="${esc(absu(T.lien+"?dl=1"))}" aria-label="Copier le lien de la version allégée">${ic("share")}</button>`:""}
    <button type="button" data-t="supprimer" data-w="${esc(T.id)}" aria-label="Supprimer la version allégée">${ic("trash-2")}</button>
    <p class="n" style="flex-basis:100%">Prête, gardée encore ${T.expire_jours} jour${T.expire_jours>1?"s":""} sur la station.</p>`;
  const reste=T.reste_s?` · environ ${dur(T.reste_s)}`:"";
  return `<div style="flex-basis:100%"><div class="n">${ic("loader-circle","l")} ${esc(T.etat==="en_cours"?"Conversion en cours : "+Math.round(T.pct)+" %"+reste:(T.message||"En attente"))}</div>
    <div class="barre" role="progressbar" aria-valuenow="${Math.round(T.pct)}" aria-valuemin="0" aria-valuemax="100"><i style="width:${Math.max(2,+T.pct||0)}%"></i></div></div>
    <button type="button" data-t="annuler" data-w="${esc(T.id)}">${ic("x")} Annuler</button>`;
}

/* design-20261222 : épisode ou film sans sous-titres français (ni audio français) : dit en tête du bloc */
function stAlerte(cle){
  let t="";
  if(cle==="film"){const x=document.querySelector("#f-options .n.st-alerte");t=x?x.textContent:""}
  else{const m=/^ep(\d+)$/.exec(cle||"");t=m&&window.ST_ALERTES?window.ST_ALERTES[+m[1]]||"":""}
  return t?`<div class="n st-alerte">${esc(t)}</div>`:"";
}
function rendre(el,d,cle){
  if(!d||!d.ok){   // pwa-telechargement-20261222 : on dit pourquoi au lieu de cacher le bloc (profil Enfants, pas de fichier…)
    if(d&&d.message){el.classList.remove("vide");el.innerHTML=`<h4>${ic("smartphone","l")} Sur ce téléphone</h4><p class="n alerte">${esc(d.message)}</p>`}
    else{el.innerHTML="";el.classList.add("vide")}
    return}
  el.classList.remove("vide");
  if(el.id==="tel-film")el.dataset.vg=JSON.stringify({id:d.id,t:d.titre||""});   // pwa-suite-20261224 (lot 5) : « Pour le voyage » (voyage.js)
  if(el.id==="tel-film"&&el.parentNode){const tvb=el.parentNode.querySelector(":scope>.tv-bt");if(tvb&&el.previousElementSibling!==tvb)tvb.after(el)}   // « Lire sur la TV » reste en premier (lot 6)
  const ouvert=!!el.querySelector("details.plus[open]");
  const ici=d.ici||{},o=d.original||{},m=d.mobile||{},dir=directSafari(d);   // pwa-flux-20261223 : original d'abord
  const bVlc=`<button type="button" class="prim" data-t="vlc">${ic("play")} Regarder</button>`;   // pwa-design-20261223b : l'original, dans VLC (dit dans la ligne sous le titre du bloc)
  let bIci="";
  /* pwa-suite-20261224 (décision de jmorin) : plus de conversion, ni à la volée ni « version allégée » : « Regarder ici » seulement quand
     Safari lit l'ORIGINAL tel quel ; sinon VLC / Infuse lisent l'original. Le code serveur de conversion reste en place, inatteignable d'ici. */
  if(dir)bIci=`<button type="button" class="prim" data-t="ici-orig" data-l="${esc(o.lien)}">${ic("play")} Regarder ici</button>`;
  const reg=dir?bIci:bVlc;   // pwa-design-20261223b : un seul « Regarder » au premier niveau (l'original) ; l'autre façon passe dans le repli
  const bAutre=dir?bVlc.replace(' class="prim"',""):bIci;
  const ext=String(o.ext||"").toUpperCase(),nomDl=(d.nom||"video")+"."+(o.ext||"mkv");
  const dl=ios&&!lisibleIos(o.ext)?`<a class="bt" href="${esc(vlcDl(o.lien+"?dl=1",nomDl))}">${ic("download")} Télécharger dans VLC (${esc(o.taille_txt||"?")})</a>`
    :lienDl(o.lien+"?dl=1",`${ic("download")} Télécharger (${esc(o.taille_txt||"?")})`);   // un seul bouton principal : regarder
  let expl=`Pleine qualité : fichier original ${esc(ext)} de ${esc(o.taille_txt||"?")}${o.debit_mbps?` · ${o.debit_mbps} Mb/s`:""}.`;
  if(dir)expl+=" « Regarder ici » lit l'original directement dans Safari.";
  let conv="";
  if(!dir)conv=`Safari ne lit pas ce ${esc(ext)} tel quel : VLC ou Infuse lisent l'original, sans rien changer.`;
  if(ios&&!lisibleIos(o.ext))expl+=` « Télécharger dans VLC » garde l'original pour le regarder hors connexion.`;
  if((o.taille||0)>LOURD)expl+=` Fichier lourd : vérifie la place libre (Réglages › Général › Stockage).`;
  const est=estimation(o.taille);
  const orig=lienDl(o.lien+"?dl=1",`${ic("file-down")} Fichier original dans Safari (${esc(o.taille_txt||"?")}${o.ext?", "+esc(ext):""})`);
  el.innerHTML=`<h4>${ic("smartphone","l")} Sur ce téléphone <small>${esc(d.nom||"")}${d.duree_txt?" · "+esc(d.duree_txt):""}</small></h4>
    <div class="tete">${reg}</div><div class="bts">${dl}</div>${stAlerte(cle)}
    <div class="lect" id="tel-lec-${cle}"></div>
    ${est?`<p class="tel-est" style="margin:8px 0 0;font-size:14px;line-height:1.45;color:var(--t2)">${esc(est)}</p>`:""}
    <details class="plus"${ouvert?" open":""}><summary>${ic("ellipsis")} Autres choix : Infuse, Safari</summary>
    ${bAutre?`<div class="bts d-autre">${bAutre}</div>`:""}<p class="n">${expl}</p>${conv?`<p class="n conv">${conv}</p>`:""}${consigneIos()}
    <div class="rang"><b>${ic("monitor-play","l")} Regarder dans VLC / Infuse</b>
      <div class="bts">${liensApps(o.lien)}</div>
      <p class="n">Meilleure qualité : lecture directe du fichier original (MKV, TrueHD, DTS, pistes multiples), sans rien enregistrer.</p>
      ${o.debit_mbps?`<p class="n">${esc(o.taille_txt||"")} · ${o.debit_mbps} Mb/s : ${esc(conseilDebit(o.debit_mbps))}.</p>`:""}
      <p class="n">Sous-titres : VLC prend la piste par défaut du fichier (souvent l'anglais). Pendant la lecture : bulle › Sous-titres › « French ».</p></div>
    <div class="rang"><b>${ic("download","l")} Télécharger autrement</b>
      ${ios&&lisibleIos(o.ext)?`<div class="bts"><a class="bt" href="${esc(vlcDl(o.lien+"?dl=1",nomDl))}">${ic("download")} Télécharger dans VLC (original, ${esc(o.taille_txt||"?")})</a></div>`:""}
      ${ios?`<p class="n">VLC enregistre l'original dans sa propre bibliothèque et le lit hors connexion (tous formats). Garder l'écran de VLC ouvert pendant le téléchargement.</p>`:""}
      <div class="bts">${orig}${ios&&autonome?`<button type="button" data-t="copier" data-l="${esc(absu(o.lien+"?dl=1"))}">${ic("share")} Copier le lien</button>`:""}</div>
      ${(o.taille||0)>LOURD?`<p class="n alerte">${esc(o.taille_txt||"")} : très lourd pour un téléphone, vérifie la place libre (Réglages › Général › Stockage).</p>`:""}</div>
    </details>
    <button type="button" class="pourquoi" data-t="pourquoi">VLC ou le téléchargement n'a pas marché ? Pourquoi</button>`;
}

let poll=null;
async function charger(el,type,id,cle,silencieux){
  let d;
  try{d=await J(`/w/mobile/info?type=${type}&id=${id}`)}catch(e){if(!silencieux){el.innerHTML="";el.classList.add("vide")}return}
  if(!document.body.contains(el)||!document.querySelector("#fiche[open]"))return;
  if(silencieux&&!(d&&d.ok))return;
  rendre(el,d,cle);   // pwa-telechargement-20261222 : bloc entier redessiné (la rangée du haut suit la progression ; « Autres choix » reste ouvert)
  clearTimeout(poll);
  const T=d&&d.ok&&d.mobile&&d.mobile.travail;
  const attend=(d&&d.ok&&d.ici&&d.ici.etat==="verification")||(T&&(T.etat==="attente"||T.etat==="en_cours"));
  if(attend)poll=setTimeout(()=>charger(el,type,id,cle,!(d.ici&&d.ici.etat==="verification")),attend&&T?4000:3000);
}

function creer(parent,type,id,cle,apres){
  const el=document.createElement("div");el.className="opt tel vide";el.id="tel-"+cle;el.dataset.type=type;el.dataset.id=id;el.dataset.cle=cle;
  apres(el);charger(el,type,id,cle,false);return el;
}

/* pwa-suite-20261224 (lot E) : version gardée à côté (gardees.js) : même bloc « Sur ce téléphone », type « mv » */
window.blocTelephoneVersion=(parent,ident,type)=>creer(parent,type||"mv",ident,(type||"mv")+"-v"+ident,n=>parent.appendChild(n));   /* lot Versions : aussi « ev » (épisode), « movie » et « ep » (principale) */

/* film : appelé par options.js après chaque rendu du bloc d'options */
window.blocTelephone=function(el,o,d){
  const anc=document.getElementById("tel-film");if(anc)anc.remove();
  if(o.type==="tv"){serieTelephone(el,o,d);return}   // pwa-telechargement-20261222
  if(o.type!=="movie"||!d)return;
  if(!d.arr_id){   // pas (encore) dans la médiathèque : rien à télécharger, on le dit
    if(d.regarder||d.telecharger){const n=document.createElement("div");n.className="opt tel";n.id="tel-film";
      n.innerHTML=`<h4>${ic("smartphone","l")} Sur ce téléphone</h4><p class="n">Pas encore dans la médiathèque : rien à télécharger sur le téléphone pour l'instant. ${d.regarder&&(d.regarder.options||[]).length?"« Regarder en streaming » marche sur le téléphone. ":""}Une fois le film dans la médiathèque (bouton « Télécharger » ou « Garder sur le disque »), les boutons « Regarder ici » et « Télécharger » apparaissent ici.</p>`;
      el.appendChild(n)}
    return}
  creer(el,"movie",d.arr_id,"film",n=>el.prepend(n));
  const apresTv=()=>{const tvb=el.querySelector(":scope>.tv-bt"),n=document.getElementById("tel-film");if(tvb&&n&&n.parentNode===el&&n.previousElementSibling!==tvb)tvb.after(n)};
  apresTv();if(el._obsTel)el._obsTel.disconnect();el._obsTel=new MutationObserver(apresTv);el._obsTel.observe(el,{childList:true});   // pwa-bugs-20261222 : un seul observateur par bloc (avant : un de plus à chaque rafraîchissement, toutes les 8 s pendant un téléchargement)   // « Lire sur la TV » (tv.js, inséré un peu plus tard) reste au-dessus   // en tête de la fiche : visible sans défiler (avant : sous les cartes streaming et médiathèque)
};

/* pwa-telechargement-20261222 : série. Sur chaque épisode qui a un fichier, un bouton « Télécharger sur ce téléphone » (ouvre le détail de l'épisode
   avec « Regarder ici » et « Télécharger ») ; au-dessus des épisodes, une carte « Télécharger la saison » (versions mobiles, file d'attente). */
let pollS=null;
function serieTelephone(el,o,d){
  const rows=[...el.querySelectorAll(".ep[data-eid]")];
  rows.forEach(r=>{const bt=r.querySelector(".bt");if(!bt||bt.querySelector("[data-tel-ep]"))return;
    bt.insertAdjacentHTML("afterbegin",`<button type="button" data-tel-ep="${+r.dataset.ep}" title="Regarder ou télécharger sur ce téléphone" aria-label="Épisode ${+r.dataset.ep} sur ce téléphone : regarder ici ou télécharger">${ic("download")}</button>`)});
  if(!rows.length)return;
  const ids=rows.map(r=>+r.dataset.eid),num={};rows.forEach(r=>num[+r.dataset.eid]=+r.dataset.ep);
  const c=document.createElement("div");c.className="opt tel tel-saison";c.id="tel-saison";
  c.innerHTML=`<h4>${ic("smartphone","l")} Saison ${+d.saison||""} sur ce téléphone</h4><p class="n">${ic("loader-circle")} Calcul des tailles…</p>`;
  const s=el.querySelector(".saisons");if(s)s.after(c);else el.prepend(c);
  chargerSaison(c,ids,num,+d.saison||0);
}
async function chargerSaison(c,ids,num,sn){
  let r;try{r=await J("/w/mobile/saison?ids="+ids.join(","))}catch(e){r={ok:false,message:"service injoignable"}}
  if(!document.body.contains(c)||!document.querySelector("#fiche[open]"))return;
  if(!r.ok){c.innerHTML=`<h4>${ic("smartphone","l")} Saison ${sn} sur ce téléphone</h4><p class="n alerte">${esc(r.message||"Indisponible pour l'instant.")}</p>`;return}
  const eps=r.episodes.filter(e=>e.ok),prets=eps.filter(e=>(e.travail||{}).etat==="pret"),reste=eps.length-prets.length-r.en_file;
  const E=id=>"E"+String(num[id]||0).padStart(2,"0");
  /* pwa-flux-20261223 : « Télécharger la saison » = les fichiers ORIGINAUX (dans VLC pour les MKV), épisode par épisode ;
     la version allégée de la saison reste possible sous « Autres choix », jamais présélectionnée. */
  const totO=eps.reduce((t,e)=>t+(e.taille||0),0);
  let h=`<h4>${ic("smartphone","l")} Saison ${sn} sur ce téléphone <small>${r.nb} épisode${r.nb>1?"s":""} · original ${esc(r.original_txt)}</small></h4>`;
  const dlEp=e=>ios&&!lisibleIos(e.ext)?`<a class="bt" href="${esc(vlcDl(e.lien+"?dl=1",(e.nom||"episode")+"."+(e.ext||"mkv")))}"><span>${ic("download")} ${E(e.id)} dans VLC</span><span>${esc(e.taille_txt||"")}</span></a>`
    :lienDl(e.lien+"?dl=1",`<span>${ic("download")} ${E(e.id)}</span><span>${esc(e.taille_txt||"")}</span>`);
  if(eps.length)h+=`<p class="n">Télécharger la saison en pleine qualité (fichiers originaux${ios&&eps.some(e=>!lisibleIos(e.ext))?", enregistrés dans VLC pour les regarder hors connexion":""}) : un toucher par épisode${totO>LOURD?" ; vérifie la place libre":""}.</p><div class="liste">${eps.map(dlEp).join("")}</div>`;
  if(false)h+=`<button type="button" data-ts="1"${r.quota_plein?" disabled":""}>${ic("smartphone")} Préparer la saison en version allégée${prets.length||r.en_file?` (${reste} restant${reste>1?"s":""})`:""} · ${esc(r.mobile_est_txt)}</button>
    <p class="n">${r.quota_plein?"Dossier des versions allégées plein (100 Go) : supprime des versions ou attends la purge.":"Qualité réduite (MP4 1080p, son stéréo), seulement si la place manque : préparée sur la station (à partir de 3 épisodes : la nuit, dès 23 h), jamais sans ta demande."}</p>`;
  if(false)h+=`<p class="n">${ic("loader-circle")} ${r.en_file} épisode${r.en_file>1?"s":""} en préparation ou en file d'attente.</p>`;
  if(false)h+=`<p class="n">${prets.length} version${prets.length>1?"s":""} allégée${prets.length>1?"s":""} prête${prets.length>1?"s":""} :</p><div class="liste">${prets.map(e=>lienDl(e.travail.lien+"?dl=1",`<span>${ic("download")} ${E(e.id)}</span><span>${esc(e.travail.taille_txt||"")}</span>`)).join("")}</div>`;
  if(eps.length&&totO)h+=`<p class="n">${esc(estimation(totO,true))}</p>`;
  h+=consigneIos();
  c.innerHTML=h;c.dataset.ids=ids.join(",");
  clearTimeout(pollS);
  c._args=[ids,num,sn];
}
document.addEventListener("click",async ev=>{
  const t=ev.target.closest("[data-tel-ep]");
  if(t){ev.preventDefault();const e=t.dataset.telEp,dt=document.querySelector(`.ep[data-ep="${e}"] [data-detail]`),pn=document.getElementById("det-"+e);
    if(dt&&pn&&pn.hidden)dt.click();
    setTimeout(()=>{const b=document.getElementById("tel-ep"+e)||pn;if(b)b.scrollIntoView({behavior:"smooth",block:"start"})},350);return}
  const b=ev.target.closest(".tel-saison [data-ts]");if(!b)return;
  const c=b.closest(".tel-saison"),[ids,num,sn]=c._args||[];if(!ids)return;
  b.disabled=true;let r;try{r=await J("/w/mobile/saison",{ids,profil})}catch(x){r={ok:false,message:"service injoignable"}}
  msg(r.message||"Fait.");if(!r.ok)b.disabled=false;else chargerSaison(c,ids,num,sn);
});

/* épisode : à l'ouverture du détail d'un épisode qui a un fichier */
document.addEventListener("click",ev=>{
  const dt=ev.target.closest("[data-detail]");if(!dt)return;
  setTimeout(()=>{
    const e=dt.dataset.detail,pn=document.getElementById("det-"+e);
    const row=document.querySelector(`.ep[data-ep="${e}"]`);
    if(!pn||pn.hidden||!row||!row.dataset.eid||document.getElementById("tel-ep"+e))return;
    document.querySelectorAll('[id^="tel-ep"]').forEach(x=>{if(x.id!=="tel-ep"+e)x.remove()});
    creer(pn,"ep",row.dataset.eid,"ep"+e,n=>pn.appendChild(n));
  },0);
});

document.addEventListener("click",async ev=>{
  const b=ev.target.closest(".tel [data-t]");if(!b)return;
  const el=b.closest(".tel"),a=b.dataset.t,type=el.dataset.type,id=+el.dataset.id,cle=el.dataset.cle;
  if(a==="copier"){try{await navigator.clipboard.writeText(b.dataset.l);msg("Lien copié (valable 48 h).")}catch(x){prompt("Lien du fichier :",b.dataset.l)}return}
  if(a==="vlc"||a==="infuse"){controleVlc(el,a==="infuse"?"Infuse":"VLC",b);return}   // pwa-vlc-20261222
  if(a==="pourquoi"){pourquoi(el);return}   // pwa-vlc-20261222
  if(a==="original"){
    const t=b.dataset.g;
    if(!await confirmerPage(`Fichier original de ${t} : très lourd pour un téléphone (Wi-Fi conseillé, place disponible à vérifier).\n\nPour regarder, il vaut mieux l'ouvrir directement dans VLC ou Infuse (bouton au-dessus) sans rien enregistrer.\n\nTélécharger quand même ?`))return;
    const l=document.createElement("a");l.href=b.dataset.l+"?dl=1";l.download="";document.body.appendChild(l);l.click();l.remove();return}
  if(a==="ici-orig"){   // pwa-flux-20261223 : Safari lit l'ORIGINAL (MP4 H.264 / HEVC) : aucune conversion, pleine qualité
    const h=document.getElementById("f-haut"),z=document.getElementById("tel-lec-"+cle);
    if(z)z.innerHTML=`<p class="n">${ic("check","l")} Lecture du fichier original (pleine qualité).</p>`;
    if(h){h.classList.add("joue");h.style.backgroundImage="";h.innerHTML=`<video controls autoplay playsinline preload="metadata" src="${esc(b.dataset.l)}"></video>`;
      const v=h.querySelector("video");v.addEventListener("error",()=>{h.innerHTML=`<div class="attente">Lecture impossible ici : utilise VLC (fichier original).</div>`});
      h.scrollIntoView({behavior:"smooth",block:"start"})}
    return}
  if(a==="ici"){
    if(!hls()){msg("Ce navigateur ne lit pas ce format : utilise VLC ou Infuse.");return}
    b.disabled=true;const z=document.getElementById("tel-lec-"+cle);
    if(z)z.innerHTML=`<p class="n">${ic("loader-circle","l")} Préparation de la lecture (quelques secondes, jusqu'à une minute pour un titre en streaming)…</p>`;
    let r;try{r=await J("/w/mobile/hls",{type,id,profil})}catch(x){r={ok:false,message:"service injoignable"}}
    b.disabled=false;
    if(!r.ok){if(z)z.innerHTML=`<p class="n alerte">${esc(r.message||"Lecture impossible pour l'instant.")}</p>`;return}
    const h=document.getElementById("f-haut");fluxActif=true;fluxId=r.flux||"";   // pwa-flux-20261223 : identifiant du flux de CETTE page (arrêt ciblé)
    if(z)z.innerHTML=`<p class="n">${ic("check","l")} Lecture lancée${r.choix?" : "+esc(r.choix):""}. Le flux s'arrête à la fermeture de la fiche (ou 10 minutes sans lecture).</p>`;
    if(h){h.classList.add("joue");h.style.backgroundImage="";h.innerHTML=`<video controls autoplay playsinline src="${esc(r.lien)}"></video>`;
      const v=h.querySelector("video");v.addEventListener("error",()=>{h.innerHTML=`<div class="attente">Lecture impossible ici : utilise VLC ou Infuse.</div>`});
      h.scrollIntoView({behavior:"smooth",block:"start"})}
    return}
  if(a==="convertir"){
    b.disabled=true;let r;try{r=await J("/w/mobile/convertir",{type,id,profil})}catch(x){r={ok:false,message:"service injoignable"}}
    msg(r.message||"Fait.");if(!r.ok)b.disabled=false;charger(el,type,id,cle,true);return}
  if(a==="annuler"||a==="supprimer"){
    if(a==="supprimer"&&!await confirmerPage("Supprimer cette version allégée ?"))return;
    b.disabled=true;let r;try{r=await J("/w/mobile/"+a,{travail:b.dataset.w,profil})}catch(x){r={ok:false,message:"Échec : la station ne répond pas."}}   // pwa-bugs-20261222 : hors ligne, plus de promesse rejetée sans message
    if(r&&r.ok===false){msg(r.message||"Refusé.");b.disabled=false;return}
    setTimeout(()=>charger(el,type,id,cle,false),1500);return}
});

/* ---------- pwa-vlc-20261222 : contrôle avant VLC / Infuse, débit réel, diagnostic ---------- */
async function mesurer(lien,octets=3145728){   // débit réel station -> téléphone, mesuré sur le fichier lui-même (3 Mo, 8 s au plus)
  const ac=new AbortController(),t=setTimeout(()=>ac.abort(),8000);let n=0,t0=0;
  try{const r=await fetch(lien,{headers:{Range:`bytes=0-${octets-1}`},cache:"no-store",credentials:"same-origin",signal:ac.signal});
    if(!r.ok||!r.body)return null;t0=performance.now();const rd=r.body.getReader();
    for(;;){const x=await rd.read();if(x.done)break;n+=x.value.length;if(n>=octets)break}
    try{rd.cancel()}catch(e){}
  }catch(e){if(!t0||n<262144)return null}finally{clearTimeout(t)}
  const s=Math.max((performance.now()-t0)/1000,0.02);return n>=262144?Math.round(n*8/s/1e5)/10:null;   // réseau local très rapide : borne basse du temps
}
const noter=c=>{try{fetch("/w/mobile/essai",{method:"POST",keepalive:true,credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify(c)}).catch(()=>{})}catch(e){}};
function altHtml(v){   // ce qu'on peut faire à la place (pwa-flux-20261223 : l'original en pleine qualité, jamais la version allégée en avant)
  const r=[];
  if(ios&&v.lien_dl)r.push(`<a class="bt" href="${esc(vlcDl(v.lien_dl,(v.nom||"video")+"."+(v.ext||"mkv")))}">${ic("download")} Télécharger dans VLC (${esc(v.taille_txt||"")})</a>`);
  /* pwa-suite-20261224 : plus de « Regarder ici » par conversion à la volée (décision de jmorin) */
  return r.length?`<div class="bts">${r.join("")}</div>`:"";
}
async function controleVlc(el,app,b){
  const type=el.dataset.type,id=+el.dataset.id,cle=el.dataset.cle,z=document.getElementById("tel-lec-"+cle);if(!z)return;
  const det=el.querySelector("details.plus");
  z.innerHTML=`<p class="n">${ic("loader-circle","l")} Vérification du fichier et de ta connexion…</p>`;z.scrollIntoView({block:"nearest",behavior:"smooth"});
  if(b)b.disabled=true;
  let v;try{v=await J(`/w/mobile/verifier?type=${type}&id=${id}`)}catch(x){v={ok:false,message:"La station ne répond pas.",conseil:"Hors de la maison : vérifie que Tailscale est actif sur l'iPhone, puis réessaie."}}
  if(b)b.disabled=false;
  if(!v||!v.ok||v.niveau==="impossible"){
    z.innerHTML=`<div class="vlc-res bad"><b>${ic("x","l")} ${app} ne pourrait pas lire ce fichier maintenant</b><p class="n">${esc(v&&v.message||"")}</p>${v&&v.conseil?`<p class="n">${esc(v.conseil)}</p>`:""}${altHtml(v||{})}</div>`;return}
  const mes=await mesurer(v.lien+"?mesure=1"),deb=v.debit_mbps||0;
  if(mes)noter({type,id,quoi:"mesure",mesure:mes,debit:deb,titre:v.titre||"",app});
  const tropLent=mes&&deb&&mes<deb*0.8,juste=mes&&deb&&!tropLent&&mes<deb*1.3;
  const srt=v.srt&&v.st_fr_voulus?absVlc(v.srt):"",nomF=(v.nom||"")+(v.ext?"."+v.ext:"");
  const a=absVlc(v.lien),url=app==="Infuse"?infuseUrl(a,srt,nomF):vlcUrl(a,srt),autre=app==="Infuse"?vlcUrl(a,srt):infuseUrl(a,srt,nomF);
  const ligne=`${esc(v.taille_txt||"")}${deb?` · ${deb} Mb/s en moyenne`:""}${mes?` · ta connexion : ~${String(mes).replace(".",",")} Mb/s`:""}`;
  let tete,cls="",corps="";
  if(tropLent){cls="att";tete=`${ic("triangle-alert","l")} Ta connexion est plus lente que ce fichier`;
    corps=`<p class="n">Fichier lourd : ${esc(v.taille_txt||"")} · ${deb} Mb/s (ta connexion : ~${String(mes).replace(".",",")} Mb/s) : ${app} peut s'arrêter pour charger. Wi-Fi rapide conseillé, ou télécharge-le dans VLC pour le regarder hors connexion.</p>${altHtml(v)}`}   // pwa-flux-20261223 : information neutre
  else if(v.niveau==="attention"||juste){cls="att";tete=`${ic("triangle-alert","l")} Prêt, mais fichier lourd`;corps=`<p class="n">${esc(v.message||"Ta connexion suffit tout juste : quelques arrêts possibles.")}</p>`}
  else tete=`${ic("check","l")} Prêt : le fichier répond${v.lecture_ms!=null?` (${(v.lecture_ms/1000).toFixed(1).replace(".",",")} s)`:""}`;
  z.innerHTML=`<div class="vlc-res ${cls}"><b>${tete}</b><p class="n">${ligne}${deb&&v.niveau!=="attention"?" : "+esc(conseilDebit(deb)):""}</p>${corps}
    ${v.copie?`<p class="n">${esc(v.copie)}</p>`:""}
    <div class="bts"><a class="bt${tropLent?"":" prim"}" data-vlc-ouvrir="${app}" href="${esc(url)}">${ic("play")} ${tropLent?"Ouvrir quand même dans ":"Ouvrir dans "}${app}</a>${ios?`<a class="bt" data-vlc-ouvrir="${app==="Infuse"?"VLC":"Infuse"}" href="${esc(autre)}">${app==="Infuse"?"VLC":"Infuse"}</a>`:""}</div>
    <p class="n">Si ${app} ne s'ouvre pas : vérifie qu'il est installé (App Store : ${app==="Infuse"?"Infuse":"« VLC for Mobile »"})${autonome?" ; depuis l'icône de l'écran d'accueil, touche « Ouvrir » quand l'iPhone le demande":""}. Lien valable 48 h.</p>
    <p class="n">${!v.st_fr_voulus?"Sous-titres : aucun n'est nécessaire (piste française).":srt?`Sous-titres français : envoyés à ${app} avec la vidéo. Hors connexion : télécharge aussi <a href="${esc(v.srt)}?dl=1" download="${esc((v.nom||"video")+".fr.srt")}">le fichier de sous-titres</a> (même nom que la vidéo).`
      :`Sous-titres français à choisir dans le lecteur : ${app==="Infuse"?"une fois pour toutes dans Infuse, Réglages › Sous-titres : Français ; sinon pendant la lecture, bulle › « French »":"pendant la lecture, bulle › Sous-titres › « French »"}.`}</p></div>`;
  z.dataset.d=JSON.stringify({type,id,titre:v.titre||""});
}
document.addEventListener("click",ev=>{   // ouverture réelle de VLC / Infuse : notée, pour savoir ensuite si l'application a bien demandé le fichier
  const a=ev.target.closest("[data-vlc-ouvrir]");if(!a)return;
  const z=a.closest(".lect");let d={};try{d=JSON.parse(z&&z.dataset.d||"{}")}catch(e){}
  if(d.type)noter({type:d.type,id:d.id,quoi:"ouverture",app:a.dataset.vlcOuvrir,titre:d.titre});
});
async function pourquoi(el){
  let d;try{d=await J("/w/mobile/diagnostic")}catch(e){d=null}
  const L=e=>`<div class="e"><b class="${e.echec?"bad":"ok"}">${esc(e.heure)} · ${esc(e.titre||"titre inconnu")}${e.app?" · "+esc(e.app):""}</b><p class="n">${esc(e.phrase)}${e.detail?" ("+esc(e.detail)+")":""}</p>${e.echec&&e.conseil?`<p class="n">${esc(e.conseil)}</p>`:""}</div>`;
  let h;
  if(!d||!d.ok)h=`<p class="n">La station ne répond pas : hors de la maison, vérifie que Tailscale est actif sur l'iPhone.</p>`;
  else if(!d.derniers.length)h=`<p class="n">Aucun essai de lecture noté pour l'instant (depuis le 22/12 au soir).</p>`;
  else{const b=d.bilan_24h||{};
    h=(d.dernier_echec?`<p><b>Dernier échec</b></p>${L(d.dernier_echec)}`:`<p class="n">Aucun échec parmi les derniers essais.</p>`)+
      `<p style="margin-top:12px"><b>Derniers essais</b></p>${d.derniers.map(L).join("")}`+
      `<p class="n" style="margin-top:10px">24 h : ${b.lectures_ok||0} lecture${(b.lectures_ok||0)>1?"s":""} reçue${(b.lectures_ok||0)>1?"s":""} par la station, ${b.echecs||0} échec${(b.echecs||0)>1?"s":""}.</p>`}
  const dl=window.designFeuille&&designFeuille("d-vlc-diag","Pourquoi ça n'a pas marché ?");
  if(dl){const c=dl.querySelector(".d-feuille-c");c.classList.add("vlc-diag");c.innerHTML=h;if(!dl.open)dl.showModal();return}
  const z=el.querySelector(".lect");if(z)z.innerHTML=`<div class="vlc-diag">${h}</div>`;
}

/* arrêt du flux à la fermeture de la fiche (en plus des 2 minutes sans requête) */
let fluxActif=false,fluxId="";   // pwa-flux-20261223 : fluxId   // pwa-bugs-20261222 : l'arrêt n'est envoyé que si « Regarder ici » a démarré un flux (avant : à chaque fermeture de fiche)
document.addEventListener("close",ev=>{if(ev.target&&ev.target.id==="fiche"){clearTimeout(poll);clearTimeout(pollS)}},true);   // pwa-bugs-20261222 : le suivi d'une conversion (toutes les 4 s) continuait fiche fermée
document.addEventListener("close",ev=>{if(ev.target&&ev.target.id==="fiche"&&fluxActif){fluxActif=false;fetch("/w/mobile/hls/arret",{method:"POST",credentials:"same-origin",keepalive:true,headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify({flux:fluxId})}).catch(()=>{});fluxId=""}},true);
/* pwa-suite-20261224 (lot 5) : le même bouton « Télécharger » (original, pleine qualité) pour la feuille « Pour le voyage » */
window.mobileSrt=d=>{if(!d||!d.srt||!d.st_fr_voulus)return "";const n=(d.nom||"video")+".fr.srt";   /* lot C : le .srt français de même nom (VLC et Infuse l'associent seuls) */
  return ios?`<a class="bt" href="${esc(vlcDl(d.srt,n))}">${ic("captions")} Sous-titres français dans VLC</a>`:lienDl(d.srt,`${ic("captions")} Sous-titres français (.srt)`)};
window.mobileTelecharger=d=>{const o=(d&&d.original)||{};if(!o.lien)return "";const nomDl=(d.nom||"video")+"."+(o.ext||"mkv");
  return ios&&!lisibleIos(o.ext)?`<a class="bt" href="${esc(vlcDl(o.lien+"?dl=1",nomDl))}">${ic("download")} Télécharger dans VLC (${esc(o.taille_txt||"?")})</a>`
    :lienDl(o.lien+"?dl=1",`${ic("download")} Télécharger (${esc(o.taille_txt||"?")})`)};
})();
