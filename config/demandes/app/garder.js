/* Carte « Garder sur le disque » (19/12/2026, chantier rapatriement-20261219 ; module serveur garder_disque.py, spécification
   plan/RAPATRIEMENT-SPEC-INTERFACE.md § 5). Chargé après options.js, qui l'appelle (window.carteGarder) après chaque rendu du bloc d'options.
   Film : une carte à côté de « Regarder » et « Télécharger ». Série : une carte pour la saison affichée + un bouton par épisode lu depuis AllDebrid.
   Masquée en profil Enfants (le serveur refuse de toute façon). Réutilise $, esc, j, msg et profil de la page.
   progression-disque-20261226 (demande de jmorin) : pendant une copie, barre laiton, pourcentage et « encore environ N min » qui bougent seuls
   (débit MESURÉ par le serveur entre deux relevés du moteur, jamais supposé), sur la fiche (film, saison, épisode) et dans « Gardés » ;
   puis « Sur le disque, vérifié ». Sondage toutes les 5 s tant qu'une copie avance, 20 s si elle attend, arrêt sinon (et page cachée).
   Leçon du 25/12 : on n'écrit dans la page que ce qui change (texte, largeur), jamais tout le bloc à chaque lecture. */
"use strict";
(function(){
const AT=(f,ms)=>window.minuteur?window.minuteur.poser(f,ms):setTimeout(f,ms),CT=h=>window.minuteur?window.minuteur.oter(h):clearTimeout(h);   /* vague 3, lot 8 : relectures sur le minuteur commun (minuteur.js, un tour toutes les 6 s) */
const css=`
.opt.garde .n.sub{margin-top:2px}
.opt.garde.grise{opacity:.6}
.opt.garde button.sec{background:transparent}
.opt.garde .btns{display:flex;flex-direction:column;gap:6px;margin-top:4px}
.gst{font-size:12px;color:var(--dim);white-space:nowrap}
.ep .bt button.gk{min-width:44px}
.eps>.opt.garde{margin:2px 0 8px}
.eps>.opt.garde h4{text-transform:none;letter-spacing:0;font-size:1rem;color:var(--txt)}
.eps>.opt.garde h4 small{text-transform:none;letter-spacing:0}
.gd-av{display:grid;gap:6px;margin:4px 0 2px}
.gd-av .gd-l1{display:flex;align-items:baseline;gap:8px;margin:0;font-size:16px;font-weight:600;color:var(--t1)}
.gd-av .gd-mot{flex:1;min-width:0;overflow-wrap:anywhere}
.gd-av .gd-pc{flex:none;font-variant-numeric:tabular-nums;color:var(--laiton)}
.gd-av .gd-b{display:block;height:6px;border-radius:3px;background:var(--s3);overflow:hidden}
.gd-av .gd-b>i,.gst .gd-mb>i{display:block;height:100%;border-radius:inherit;background:var(--laiton);transition:width .6s cubic-bezier(.4,0,.2,1)}
.gd-av .gd-l2{margin:0;font-size:14px;color:var(--t2);font-variant-numeric:tabular-nums}
.gd-av[hidden],.gd-av [hidden]{display:none}
.gst{display:inline-flex;align-items:center;gap:6px;font-variant-numeric:tabular-nums}
.gst .gd-mb{display:inline-block;width:48px;height:4px;border-radius:2px;background:var(--s3);overflow:hidden}
#gd-bloc{display:block;margin:12px 0 4px;padding:12px 16px;background:var(--s1);border-radius:12px}
#gd-bloc .gd-av{margin:0}
@media(max-width:899px){#gd-bloc{order:-4}}   /* comme « En route vers chez toi » (progression.js) : visible sans ouvrir « Plus d'options » */
#g-copies ul{list-style:none;margin:0;padding:0;display:grid;gap:8px}
#g-copies .gd-ligne{display:grid;gap:6px;width:100%;min-height:56px;padding:12px 16px;border:0;border-radius:12px;background:var(--s1);color:var(--t1);text-align:left;font:inherit;cursor:pointer}
#g-copies .gd-t{font-size:14px;color:var(--t2);overflow-wrap:anywhere}
#g-copies .gd-ligne:focus-visible{outline:2px solid var(--laiton);outline-offset:2px}
@media(prefers-reduced-motion:reduce){.gd-av .gd-b>i,.gst .gd-mb>i{transition:none}}
`;
const st=document.createElement("style");st.textContent=css;document.head.appendChild(st);

const ACTIFS=["demande","en_file","en_cours","nouvelle_version_en_cours","echec_a_reessayer","retour_en_cours"];
let CTX=null,timer=null;
/* correctif-garder-suivi (27/12) : après un appui sur « Garder » (film, saison, épisode par « … », « Tu as adoré » de notes.js), la page
   suit l'état au moins 60 s même si elle lit « aucun » (la station n'a pas encore publié) ; tant que la demande n'est pas vue, le bloc du
   haut dit « Copie demandée » ; une lecture ratée (Wi-Fi -> 4G) ne coupe plus le suivi. Une seule chaîne de lecture (timer), arrêtée à la
   fermeture ou à l'ouverture d'une autre fiche (window.ficheN). SUIVI = {k, fn, t (fin), ep, garder, avant, vu} ; DELAI = cadence en cours. */
let SUIVI=null,DELAI=0,DERNIER=null;
/* 02/01/2027 (retour du propriétaire : « parfois pas présent » sur l'iPhone) : lecture ratée hors suivi -> cinq nouveaux essais espacés, puis arrêt ;
   RATES est compté par fiche et par saison, remis à zéro par une lecture réussie. Avant, la carte manquait jusqu'à la fermeture de la fiche. */
const REPRISES=[2000,4000,8000,15000,30000];
let RATES={k:"",n:0};
const cleRates=c=>c.fn+":"+cleSuivi(c);
const SUIVI_MS=60000;
const cleSuivi=c=>c?`${c.type}:${+c.tmdb}${c.type==="tv"?":"+c.saison:""}`:"";
const enSuivi=c=>!!(SUIVI&&c&&SUIVI.k===cleSuivi(c)&&SUIVI.fn===window.ficheN&&Date.now()<SUIVI.t);
const etatEp=(s,c,e)=>{const x=s&&(s.par_episode||{})[`${c.saison}:${e}`];return x?x.etat:"aucun"};
function suivre(c,ep,garder){
  if(!CTX||cleSuivi(c)!==cleSuivi(CTX))return false;               // fiche fermée ou autre fiche pendant la confirmation
  const d=DERNIER&&DERNIER.k===cleSuivi(CTX)?DERNIER.s:null;
  SUIVI={k:cleSuivi(CTX),fn:CTX.fn,t:Date.now()+SUIVI_MS,ep:ep==null?null:+ep,garder:!!garder,vu:false,
    avant:ep!=null?etatEp(d,CTX,+ep):(d?d.etat:"aucun")};
  CT(timer);timer=setTimeout(rafraichir,800);
  return true;
}
function vuDans(s,S,c){                                            /* la station a-t-elle pris la demande ? */
  if(S.ep!=null){const e=etatEp(s,c,S.ep);return ACTIFS.includes(e)||(e!=="aucun"&&e!==S.avant)}
  return ACTIFS.includes(s.etat)||Object.values(s.par_episode||{}).some(x=>ACTIFS.includes(x.etat))||(s.etat!=="aucun"&&s.etat!==S.avant);
}
/* notes.js (« Tu as adoré : le garder ? », « Mes favoris sur le disque ») : suivre la copie si la fiche de ce titre est ouverte */
window.garderSuivre=o=>!!(o&&o.tmdb&&CTX&&suivre({type:o.type,tmdb:+o.tmdb,saison:o.saison!=null?o.saison:CTX.saison},o.episode,true));

/* ---------- avancement d'une copie (progression-disque-20261226) : modèle -> squelette -> mise à jour de ce qui change seulement ---------- */
const pc=p=>p==null?"":`${Math.floor(Math.max(0,Math.min(100,+p)))} %`;   /* 99,6 % ne s'affiche pas « 100 % » avant la fin */
function modele(a,o){
  /* a = avance du serveur ; o = {serie, nouvelle} -> {mot, pc, w (null : pas de barre), l2} */
  if(!a)return null;
  const p=a.pct!=null?Math.max(0,Math.min(100,+a.pct)):null;
  const autres=a.en_attente?`${a.en_copie>1?a.en_copie+" épisodes en copie":"1 épisode en copie"}, ${a.en_attente} en attente`:(a.en_copie>1?`${a.en_copie} épisodes en copie`:"");
  const join=(...x)=>x.filter(Boolean).join(" · ");
  if(a.phase==="pause")return {mot:"Copie en pause",pc:pc(p),w:p,l2:join(autres,"La télé lit quelque chose : la copie reprend toute seule après.")};
  if(a.phase==="verification")return {mot:"Vérification de la copie",pc:a.reste_txt||p!=null&&a.en_attente?pc(p):"",w:p,
    l2:join(autres,a.reste_txt||"Copie terminée : relecture du disque pour vérifier qu'elle est identique.")};
  if(a.phase==="rangement")return {mot:"Presque fini",pc:pc(p),w:p,l2:join(autres,"Copie vérifiée, mise en place sur le disque.")};
  const t=a.silence_min?`Pas de nouvelles de la copie depuis ${a.silence_min} min`:a.reste_txt?`${a.reste_txt} de copie, puis la vérification`:"Calcul du temps restant…";
  return {mot:o&&o.nouvelle?"Nouvelle version en copie":"Copie sur le disque",pc:pc(p),w:p,l2:join(autres,t)};
}
const avHTML=m=>`<div class="gd-av"><p class="gd-l1"><span class="gd-mot">${esc(m.mot)}</span><span class="gd-pc"${m.pc?"":" hidden"}>${esc(m.pc)}</span></p>`
  +`<span class="gd-b" role="progressbar" aria-label="Copie sur le disque" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${m.w==null?0:Math.floor(m.w)}"${m.w==null?" hidden":""}><i style="width:${m.w==null?0:m.w}%"></i></span>`
  +`<p class="gd-l2"${m.l2?"":" hidden"}>${esc(m.l2)}</p></div>`;
function poser(n,f,v){if(n&&n[f]!==v)n[f]=v}                          /* n'écrit que si la valeur change */
function attr(n,k,v){if(n&&n.getAttribute(k)!==v){if(v==null)n.removeAttribute(k);else n.setAttribute(k,v)}}
function avMaj(r,m){
  const b=r.querySelector(".gd-b"),i=b&&b.firstElementChild,x=r.querySelector(".gd-pc"),l=r.querySelector(".gd-l2");
  poser(r.querySelector(".gd-mot"),"textContent",m.mot);
  poser(x,"textContent",m.pc);poser(x,"hidden",!m.pc);
  poser(b,"hidden",m.w==null);attr(b,"aria-valuenow",String(m.w==null?0:Math.floor(m.w)));
  if(i&&i.style.width!==(m.w==null?0:m.w)+"%")i.style.width=(m.w==null?0:m.w)+"%";
  poser(l,"textContent",m.l2);poser(l,"hidden",!m.l2);
}

const hhmm=t=>{try{return new Date(t*1000).toLocaleTimeString("fr-FR",{hour:"2-digit",minute:"2-digit"})}catch(e){return ""}};
const jour=s=>{const m=/^(\d{4})-(\d\d)-(\d\d)/.exec(s||"");return m?`${m[3]}/${m[2]}`:""};
const url=(c,q)=>`/w/garder-local/etat?type=${c.type}&tmdb=${c.tmdb}${c.saison!=null?"&saison="+c.saison:""}${c.episode!=null?"&episode="+c.episode:""}${q||""}`;

async function poster(c,action,b){
  if(b)b.disabled=true;
  try{
    const corps={type:c.type,tmdb:+c.tmdb,action,profil:"parent",origine:"8480"};
    if(c.saison!=null)corps.saison=c.saison;
    if(c.episode!=null)corps.episode=c.episode;
    const r=await fetch("/w/garder-local",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify(corps)});
    const d=await r.json();
    msg(d.message||d.erreur||(d.ok?"Fait.":"Refusé."));
    return d;
  }catch(e){msg("Échec : service injoignable");return {ok:false}}
  finally{if(b)b.disabled=false}
}

/* ---------- rendu de la carte ---------- */
const AVS="\u0000av\u0000";let AV=null;                 /* emplacement de l'avancement dans la carte (rempli par carteAv) */
function carteAv(s,c){AV=null;const k=carte(s,c);return {k,m:AV,h:AV?k.replace(AVS,avHTML(AV)):k}}
function carte(s,c){
  if(s.ok===false)return "";                                   // profil Enfants (refus serveur) ou erreur : aucune carte
  const serie=c.type==="tv";
  const titre=serie?(c.episode!=null?"Garder cet épisode sur le disque":`Garder la saison ${c.saison} sur le disque`):"Garder sur le disque";
  const e=s.etat;
  if(s.registre_illisible)return `<div class="opt garde grise"><h4>${ic("hard-drive","l")} Garder sur le disque</h4><div class="n">Service en maintenance, réessayer plus tard.</div></div>`;
  if(!s.dans_mediatheque)return "";
  const pied=s.station&&s.station!=="ok"?`<div class="n sub">Le service de copie de la station n'a pas encore publié son état : la demande attendra son passage.</div>`:"";
  let h="",btn="";
  const msgs=s.message?`<div class="n sub">${esc(s.message)}</div>`:"";
  if(e==="aucun"||e==="refuse"||e==="echec_definitif"){
    /* 02/01/2027 (retour du propriétaire : « parfois pas présent ») : fichier déjà local, rien à copier : on le dit, au lieu de ne rien montrer
       (« Plus d'options », alors vide, disparaissait aussi). Emplacement inconnu ou hors médiathèque : toujours rien. */
    if(!s.eligible&&e==="aucun")return s.raison==="Déjà sur le disque."?`<div class="opt garde" id="o-garder" data-e="sur_place"><h4>${ic("hard-drive","l")} Déjà sur le disque</h4><div class="n">${serie?(c.episode!=null?"Cet épisode est":`Les épisodes présents de la saison ${c.saison} sont`):"Ce film est"} chez toi en fichier complet : lecture sans Internet, rien à copier.</div></div>`:"";
    const taille=s.taille_txt?`${esc(s.taille_txt)}, ${esc(s.duree_txt||"")}`:"";
    if(e==="aucun"){
      h=`<div class="n">Copie à l'identique sur le disque de la station${taille?` (${taille})`:""}. Lecture sans Internet ni attente aux sauts. Les mises à niveau restent automatiques.</div>`
        +(s.trident?`<div class="n sub">Série du disque de la maison : chaque épisode est copié sur ce disque, au même endroit ; l'état vu et la reprise ne bougent pas. La station garde toujours de la place libre sur ce disque et signale les épisodes qui attendront.</div>`:"")
        +(s.trident_film?`<div class="n sub">Le fichier sera rangé sur le disque de la station : la fiche de la box est refaite, l'état vu et la reprise sont conservés.</div>`:"")
        +(s.place_txt?`<div class="n sub">Place disponible : ${esc(s.place_txt)}${s.place_suffisante===false?" : insuffisante pour ce titre":""}</div>`:"");
      btn=`<button class="prim" data-g="garder" ${s.place_suffisante===false?"disabled":""}>${esc(titre)}</button>`;
    }else{
      h=`<div class="n">${esc(s.message||"La demande précédente n'a pas abouti.")}</div>`;
      btn=`<button class="prim" data-g="garder">Réessayer</button>`;
    }
  }else if(e==="demande")h=`<div class="q">Demandé</div>${msgs}`;
  else if(e==="en_file")h=`<div class="q">En file d'attente</div>${msgs}`;
  else if(e==="en_cours"||e==="nouvelle_version_en_cours"){
    /* progression-disque-20261226 : barre laiton, % et temps restant mesurés (modele) ; le squelette ne change pas tant que la copie avance */
    const m=modele(s.avance,{nouvelle:e==="nouvelle_version_en_cours"})
      ||{mot:e==="nouvelle_version_en_cours"?"Nouvelle version en copie":"Copie sur le disque",pc:pc(s.pct),w:s.pct!=null?Math.max(0,Math.min(100,+s.pct)):null,l2:""};
    AV=m;
    h=AVS
      +(serie&&s.episodes&&c.episode==null&&s.episodes.total?`<div class="n sub">${s.episodes.sur_le_disque} épisode${s.episodes.sur_le_disque>1?"s":""} sur ${s.episodes.total} déjà sur le disque</div>`:"")
      +(s.message&&!/^(Copie en cours|Vérification|En pause)/.test(s.message)?msgs:"");
  }else if(e==="nouvelle_version_locale")h=`<div class="q">Déjà sur le disque (nouvelle version importée directement)</div>${msgs}`;
  else if(e==="echec_a_reessayer")h=`<div class="q">${esc(s.message||"Échec passager")}</div>${s.prochain_essai?`<div class="n sub">Nouvel essai automatique vers ${hhmm(s.prochain_essai)}.</div>`:""}`;
  else if(e==="retour_en_cours")h=`<div class="q">Retour au streaming en cours…</div>${msgs}`;
  else if(e==="sur_le_disque"){
    const ep=s.episodes;
    h=`<div class="q">${ep&&c.episode==null?`${ep.sur_le_disque} épisode${ep.sur_le_disque>1?"s":""} sur ${ep.total} sur le disque, vérifiés`:`Sur le disque, vérifié${s.date?" (depuis le "+jour(s.date)+")":""}`}</div>${msgs}`;
    if(s.peut_revenir)btn+=`<button class="sec" data-g="retour">Revenir au streaming</button>`;
    if(serie&&ep&&ep.sur_le_disque<ep.total&&c.episode==null)btn=`<button data-g="garder">Garder les autres épisodes</button>`+btn;
  }
  return `<div class="opt garde${e==="sur_le_disque"?" reco":""}" id="o-garder" data-e="${esc(e)}"><h4>${ic("hard-drive","l")} Garder sur le disque <small>copie locale, vérifiée</small></h4>${h}${pied}${btn?`<div class="btns">${btn}</div>`:""}</div>`;
}

function marquerEpisodes(s){
  /* progression-disque-20261226 : n'écrit que si le repère de l'épisode change ; le pourcentage et la petite barre sont mis à jour sur place */
  const par=s.par_episode||{};
  document.querySelectorAll("#f-options .ep[data-ep]").forEach(r=>{
    const old=r.querySelectorAll(".gst"),x=par[`${CTX.saison}:${r.dataset.ep}`];
    if(!x){old.forEach(n=>n.remove());return}
    const cours=x.etat==="en_cours"||x.etat==="nouvelle_version_en_cours",ph=x.phase||"copie";
    const mot=x.etat==="sur_le_disque"?"sur le disque, vérifié":cours?(ph==="pause"?"copie en pause":ph==="verification"?"vérification":ph==="rangement"?"presque fini":"copie"):
      x.etat==="echec_definitif"?"échec":x.etat==="retour_en_cours"?"retour…":"en attente";
    const w=cours&&x.pct!=null&&ph!=="verification"?Math.max(0,Math.min(100,+x.pct)):null;
    const sq=`${mot}|${w!=null}`;                                    /* squelette : change quand l'étape change, pas à chaque pour cent */
    const txt=w!=null?`${mot} ${pc(w)}`:mot,tit=cours&&x.reste_txt?x.reste_txt:"";
    let g=old[0];old.forEach((n,i)=>{if(i)n.remove()});
    if(!g||g.dataset.sq!==sq){
      if(g)g.remove();
      const z=[...r.querySelectorAll(".tt>span")].find(n=>!n.classList.contains("gst")&&!n.classList.contains("pg-ep"))||r.querySelector(".tt span");if(!z)return;
      z.insertAdjacentHTML("afterend",` <span class="gst" data-sq="${esc(sq)}">${ic("hard-drive")}<span class="gd-tx">${esc(txt)}</span>${w!=null?`<span class="gd-mb" aria-hidden="true"><i style="width:${w}%"></i></span>`:""}</span>`);
      g=r.querySelector(".gst");
    }
    poser(g.querySelector(".gd-tx"),"textContent",txt);attr(g,"title",tit||null);
    const i=g.querySelector(".gd-mb>i");if(i&&w!=null&&i.style.width!==w+"%")i.style.width=w+"%";
  });
}

function poserCarte(c,R){
  const h=R.h;if(!h)return;
  if(c.type==="movie"){const g=document.querySelector("#f-options .choix");if(g)g.insertAdjacentHTML("beforeend",h)}
  else{const z=document.querySelector("#f-options .saisons");if(z)z.insertAdjacentHTML("afterend",h)}
  const n=document.getElementById("o-garder");if(n){n.__h=h;n.__k=R.k}
}
async function rafraichir(){
  const c=CTX;                                                   // lot Fiable (26/12) : la fiche peut se fermer (CTX=null) ou changer pendant l'attente
  if(!c||c.fn!==window.ficheN||!document.getElementById("f-options")||!$("#fiche").open)return;   // correctif-garder-suivi : autre fiche -> la chaîne s'arrête
  if(document.hidden){CT(timer);timer=AT(rafraichir,5000);return}   // progression-disque : aucune lecture page cachée (5 s : simple attente locale)
  let s;try{s=await j(url(c))}catch(e){s=null}
  if(c!==CTX||c.fn!==window.ficheN||!$("#fiche").open)return;   // fermée ou autre fiche : la réponse ne s'écrit nulle part
  if(!s||typeof s!=="object"){                                     // correctif-garder-suivi : lecture ratée -> on réessaie si l'on suivait
    CT(timer);timer=null;
    if(DELAI||enSuivi(c)){timer=AT(rafraichir,Math.max(5000,DELAI));return}
    const k=cleRates(c);if(RATES.k!==k)RATES={k,n:0};
    if(RATES.n<REPRISES.length)timer=setTimeout(rafraichir,REPRISES[RATES.n++]);
    return;
  }
  RATES={k:"",n:0};
  DERNIER={k:cleSuivi(c),fn:c.fn,s};
  const S=enSuivi(c)?SUIVI:null;
  if(S&&!S.vu&&vuDans(s,S,c))S.vu=true;
  const attente=S&&S.garder&&!S.vu;                                /* demande envoyée, pas encore publiée par la station */
  if(attente&&S.ep==null&&!ACTIFS.includes(s.etat)&&s.etat!=="sur_le_disque")s=Object.assign({},s,{etat:"demande",message:""});
  if(attente&&S.ep!=null)s=Object.assign({},s,{par_episode:Object.assign({},s.par_episode,{[`${c.saison}:${S.ep}`]:{etat:"demande"}})});
  const old=document.getElementById("o-garder");
  const R=carteAv(s,c),h=R.h;
  if(old&&R.m&&old.__k===R.k&&old.querySelector(".gd-av")){        // progression-disque : même carte, seuls le %, la barre et le temps bougent
    avMaj(old.querySelector(".gd-av"),R.m);old.__h=h;
  }else if(!(old&&old.__h===h)){                                   // leçon du 25/12 : rien n'est réécrit si le bloc n'a pas changé
    if(old)old.remove();
    poserCarte(c,R);
  }
  {/* correctif-garder-suivi : demandée ou en file -> le bloc du haut le dit (barre vide), sans disparaître avant le début de la copie */
    const ef=S&&S.ep!=null?etatEp(s,c,S.ep):s.etat,b=document.getElementById("gd-bloc");
    const file=["demande","en_file"].includes(ef)&&(attente||(S&&S.garder)||(b&&b.dataset.k===cleBloc(c)));
    blocVisible(R.m||(attente||file?{mot:ef==="en_file"?"En file d'attente":"Copie demandée",pc:"",w:0,
      l2:(S&&S.ep!=null?`Épisode ${S.ep} · `:"")+(ef==="en_file"?(S&&S.ep!=null||!s.message?"Elle démarre dès que possible.":s.message):"Elle démarre dans quelques secondes.")}:null),s,c);}
  if(c.type==="tv")marquerEpisodes(s);
  CT(timer);timer=null;
  const eps=Object.values(s.par_episode||{});
  const bouge=s.avance&&s.avance.phase!=="pause"||eps.some(x=>x.etat==="en_cours"||x.etat==="nouvelle_version_en_cours");
  const actif=bouge||ACTIFS.includes(s.etat)||eps.some(x=>ACTIFS.includes(x.etat));
  if(S&&S.vu&&!actif)SUIVI=null;                                   // demande vue puis finie (ou refusée) : plus besoin d'insister
  /* 5 s si une copie avance, 20 s si elle attend ; correctif-garder-suivi : 2 s tant que la demande n'est pas vue, 3 s ensuite pendant la fenêtre */
  DELAI=bouge?5000:enSuivi(c)?(SUIVI.vu?3000:2000):actif?20000:0;
  if(DELAI)timer=DELAI>=5000?AT(rafraichir,DELAI):setTimeout(rafraichir,DELAI);   // vague 3 (minuteur commun) pour 5 et 20 s ; le suivi rapproché (2-3 s) garde son propre délai
}
document.addEventListener("visibilitychange",()=>{if(!document.hidden&&CTX&&timer){CT(timer);timer=setTimeout(rafraichir,300)}});   // page cachée : rafraichir sort tout de suite (ci-dessous)

/* progression-disque-20261226 : la carte vit dans « Plus d'options » (design.js, replié) ; pendant une copie, sa barre est AUSSI montrée en
   haut de la fiche (juste après « En route vers chez toi » s'il est là, jamais devant : aucune course entre les deux blocs), puis
   « Sur le disque, vérifié » jusqu'à la fermeture de la fiche. Rien en cours ni vu pendant cette ouverture : pas de bloc. */
const cleBloc=c=>c?`${c.type}:${c.tmdb}:${c.saison==null?"":c.saison}:${c.episode==null?"":c.episode}`:"";
function blocVisible(m,s,c){
  let b=document.getElementById("gd-bloc");
  const k=cleBloc(c),fini=s.etat==="sur_le_disque"&&b&&b.dataset.k===k;
  if(!m&&!fini){if(b)b.remove();return}
  const pre=c.type==="tv"&&c.episode==null&&c.saison!=null?`Saison ${c.saison} · `:"";
  const M=m?Object.assign({},m,{mot:pre+m.mot}):{mot:pre+(s.episodes&&c.episode==null?`${s.episodes.sur_le_disque} épisode${s.episodes.sur_le_disque>1?"s":""} sur ${s.episodes.total} sur le disque, vérifiés`:"Sur le disque, vérifié"),pc:"100 %",w:100,l2:""};
  const zone=document.querySelector("#f-corps .fiche-txt");if(!zone)return;
  if(!b||b.dataset.k!==k){if(b)b.remove();
    zone.insertAdjacentHTML("afterbegin",`<section id="gd-bloc" aria-label="Copie sur le disque">${avHTML(M)}</section>`);b=document.getElementById("gd-bloc");b.dataset.k=k}
  else avMaj(b.querySelector(".gd-av"),M);
  const pg=document.getElementById("pg-bloc"),av=b.previousElementSibling;   /* place stable : après #pg-bloc s'il existe, sinon en tête */
  if(b.parentNode!==zone||(pg&&pg.parentNode===zone?av!==pg:zone.firstElementChild!==b))(pg&&pg.parentNode===zone?pg.after(b):zone.prepend(b));
}

/* appelé par options.js après chaque rendu du bloc (film : d.telecharger.fichier ; série : saison affichée, épisodes lus depuis AllDebrid) */
window.carteGarder=function(el,o,d){
  CT(timer);timer=null;CTX=null;DELAI=0;                 // correctif-garder-suivi : une seule chaîne ; SUIVI reste (même fiche re-rendue)
  {const b=document.getElementById("gd-bloc");if(b&&(!o||!o.tmdb||!b.dataset.k.startsWith(`${o.type}:${+o.tmdb}:`)))b.remove()}   // autre fiche : le bloc part
  if(typeof profil!=="undefined"&&profil==="enfants")return;
  if(!o||!o.tmdb||(o.type!=="movie"&&o.type!=="tv"))return;
  if(o.type==="movie"){
    const f=(d.telecharger||{}).fichier;
    if(!f&&!(d.telecharger||{}).present)return;
    CTX={type:"movie",tmdb:+o.tmdb,titre:o.titre||d.titre||"",fn:window.ficheN};
  }else{
    if(d.saison==null||d.refuse)return;
    CTX={type:"tv",tmdb:+o.tmdb,saison:d.saison,titre:o.titre||d.titre||"",eps:d.episodes||[],fn:window.ficheN};
    // un bouton par épisode lu depuis AllDebrid (provenance A) : même flux que la carte, sur l'épisode
    (d.episodes||[]).forEach(e=>{   // 22/12 : séries du Trident comprises (copie en place)
      const f=e.fichier;if(!f||f.provenance!=="A")return;
      const r=el.querySelector(`.ep[data-ep="${e.e}"] .bt`);
      if(r&&!r.querySelector(".gk"))r.insertAdjacentHTML("afterbegin",`<button class="gk" data-g="garder-ep" data-e="${e.e}" title="Garder sur le disque" aria-label="Garder l'épisode ${e.e} sur le disque">${ic("hard-drive")}</button>`);
    });
  }
  /* 02/01/2027 : fiche redessinée (même ouverture, même titre, même saison) : la carte connue est remise tout de suite, puis relue ; elle
     disparaissait le temps de la lecture, et pour de bon si celle-ci échouait. Pas pendant un suivi : la relecture dit alors l'état demandé. */
  if(DERNIER&&DERNIER.fn===CTX.fn&&DERNIER.k===cleSuivi(CTX)&&!enSuivi(CTX)&&!document.getElementById("o-garder"))poserCarte(CTX,carteAv(DERNIER.s,CTX));
  rafraichir();
};

document.addEventListener("click",async ev=>{
  const b=ev.target.closest('[data-g="garder"],[data-g="garder-ep"],[data-g="retour"]');if(!b)return;
  if(!CTX){ev.preventDefault();window.journalAppui&&window.journalAppui("garder.js : fiche sans contexte ("+b.dataset.g+")");typeof msg==="function"&&msg("La fiche se met à jour : touche encore une fois dans un instant.","err");return}   // 29/12 : plus de sortie silencieuse (appui « sans effet »)
  // parcours-20261227 : « Pas pour moi » (gestes.js) porte aussi data-g ; il ouvrait « Garder sur le disque ? »
  ev.preventDefault();
  const C0=CTX,a=b.dataset.g,nom=C0.titre||"ce titre";           // lot Fiable : le titre touché et confirmé, même si la fiche est refaite ou fermée pendant la confirmation
  let r=null,epT=null;
  if(a==="retour"){
    if(!await confirmerPage("La copie locale part dans la corbeille (14 jours) et le titre redevient un lien de lecture.\n\nRevenir au streaming pour « "+nom+" » ?"))return;
    r=await poster(C0,"retour",b);
  }else if(a==="garder-ep"){
    const c=Object.assign({},C0,{episode:+b.dataset.e});
    const ep=(C0.eps||[]).find(x=>x.e===c.episode),f=ep&&ep.fichier;
    if(!await confirmerPage(`Garder « ${nom} » S${String(c.saison).padStart(2,"0")}E${String(c.episode).padStart(2,"0")} sur le disque ?\n${f&&f.taille_txt?f.taille_txt+". ":""}Copie à l'identique, vérifiée ; elle se met en pause pendant les lectures sur la télé.`))return;
    epT=c.episode;r=await poster(c,"garder",b);
  }else{
    const s=await Promise.race([j(url(C0)).catch(()=>({})),new Promise(r=>setTimeout(()=>r({}),2000))]);   // 29/12 : la confirmation s'ouvre au plus tard après 2 s, même si la taille ne revient pas (iPhone : « pas de confirmation »)
    const t=s.taille_txt?`${s.taille_txt}, ${s.duree_txt||""}`:"";
    if(!await confirmerPage(`Garder « ${nom} »${C0.type==="tv"?" (saison "+C0.saison+")":""} sur le disque ?\n${t?t+"\n":""}Copie à l'identique, vérifiée ; elle se met en pause pendant les lectures sur la télé.`))return;
    r=await poster(C0,"garder",b);
  }
  /* correctif-garder-suivi : demande acceptée -> suivi d'au moins 60 s (première lecture à 0,8 s) ; sinon une seule relecture, comme avant */
  if(!(r&&r.ok&&suivre(C0,epT,a!=="retour"))){CT(timer);timer=setTimeout(rafraichir,800)}   // rafraichir ne fait rien si la fiche est fermée entre-temps
});
$("#fiche").addEventListener("close",()=>{CT(timer);timer=null;CTX=null;SUIVI=null;DELAI=0;const b=document.getElementById("gd-bloc");if(b)b.remove()});

/* ---------- « Gardés » : copies en cours (progression-disque-20261226) ----------
   Une ligne par film ou saison en copie : titre, barre, %, temps restant ; toucher ouvre la fiche. Lue quand la vue s'ouvre (crochet sur
   window.chargerGardes), puis toutes les 5 s tant qu'une copie avance (20 s si elle attend), arrêt dès que rien n'est en cours ou vue quittée. */
let GT=null,GC=null;
const enfantsG=()=>(typeof profil!=="undefined"&&profil==="enfants")||document.body.classList.contains("enfants");
const vueG=()=>{const v=document.getElementById("vue-gardes");return v&&!v.hidden&&!document.hidden?v:null};
function ligneG(x){
  const a=x.avance||{},m=a.phase==="attente"?{mot:"En attente de copie",pc:"",w:null,l2:x.episodes>1?x.episodes+" épisodes":""}:modele(a,{});
  const t=x.type==="tv"&&x.saison!=null?`${x.titre} · saison ${x.saison}`:x.titre;
  return {k:`${x.type}:${x.tmdb}:${x.saison==null?"":x.saison}`,t,m,x};
}
async function lireGardes(){
  CT(GT);GT=null;
  const v=vueG(),old=document.getElementById("g-copies");
  if(!v||enfantsG()){if(old&&enfantsG())old.remove();return}
  let d;try{d=await j(`/w/garder-local/avancement?profil=${encodeURIComponent(typeof profil!=="undefined"?profil:"parent")}`)}catch(e){d=null}
  if(!vueG())return;
  const L=d&&d.ok&&Array.isArray(d.copies)?d.copies.map(ligneG):[];
  let sec=document.getElementById("g-copies");
  const ou=document.getElementById("g-corps");
  if(!L.length){if(sec)sec.remove();GC=null;return}
  const sq=L.map(l=>l.k+"|"+l.t).join("\n");                   /* squelette : les lignes ; le reste (%, barre, temps) est mis à jour sur place */
  if(!sec||sec.dataset.sq!==sq){
    if(sec)sec.remove();
    if(!ou)return;
    ou.insertAdjacentHTML("beforebegin",`<section class="g-sec" id="g-copies"><h2>Copie en cours</h2><ul role="list">${L.map((l,i)=>
      `<li><button type="button" class="gd-ligne" data-gd-i="${i}" aria-label="${esc(l.t)} : ouvrir la fiche"><span class="gd-t">${esc(l.t)}</span>${avHTML(l.m)}</button></li>`).join("")}</ul></section>`);
    sec=document.getElementById("g-copies");sec.dataset.sq=sq;
  }else L.forEach((l,i)=>{const b=sec.querySelector(`[data-gd-i="${i}"] .gd-av`);if(b)avMaj(b,l.m)});
  GC=L;
  const bouge=L.some(l=>["copie","verification","rangement"].includes((l.x.avance||{}).phase));
  GT=AT(lireGardes,bouge?5000:20000);
}
document.addEventListener("click",ev=>{
  const b=ev.target.closest("#g-copies [data-gd-i]");if(!b||!GC)return;
  const l=GC[+b.dataset.gdI];if(l&&typeof ouvrirFiche==="function")ouvrirFiche({type:l.x.type,tmdb:+l.x.tmdb,titre:l.x.titre});
});
document.addEventListener("visibilitychange",()=>{if(!document.hidden&&vueG()&&document.getElementById("g-copies"))lireGardes()});
function crochetGardes(){
  const f=window.chargerGardes;if(typeof f!=="function"||f.__gd)return;
  const g=function(){const r=f.apply(this,arguments);Promise.resolve(r).finally(()=>setTimeout(lireGardes,0));return r};
  g.__gd=1;window.chargerGardes=g;
}
crochetGardes();window.addEventListener("load",()=>{crochetGardes();if(vueG())lireGardes()});
})();
