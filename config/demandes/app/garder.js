/* Carte « Garder sur le disque » (19/12/2026, chantier rapatriement-20261219 ; module serveur garder_disque.py, spécification
   plan/RAPATRIEMENT-SPEC-INTERFACE.md § 5). Chargé après options.js, qui l'appelle (window.carteGarder) après chaque rendu du bloc d'options.
   Film : une carte à côté de « Regarder » et « Télécharger ». Série : une carte pour la saison affichée + un bouton par épisode lu depuis AllDebrid.
   Masquée en profil Enfants (le serveur refuse de toute façon). Réutilise $, esc, j, msg et profil de la page. */
"use strict";
(function(){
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
`;
const st=document.createElement("style");st.textContent=css;document.head.appendChild(st);

const ACTIFS=["demande","en_file","en_cours","nouvelle_version_en_cours","echec_a_reessayer","retour_en_cours"];
let CTX=null,timer=null;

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
    if(!s.eligible&&e==="aucun")return "";                        // fichier « H » : déjà local, rien à proposer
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
    const p=s.pct!=null?Math.max(0,Math.min(100,+s.pct)):null;
    h=`<div class="q">${e==="nouvelle_version_en_cours"?"Sur le disque ; nouvelle version en cours de copie":(p!=null&&p>=100?"Vérification":"Copie en cours…")}${p!=null?` · ${Math.round(p)} %`:""}</div>`
      +(p!=null?`<div class="barre"><i style="width:${p}%"></i></div>`:"")
      +(serie&&s.episodes&&c.episode==null&&s.episodes.total?`<div class="n sub">${s.episodes.sur_le_disque} épisode${s.episodes.sur_le_disque>1?"s":""} sur ${s.episodes.total} déjà sur le disque</div>`:"")+msgs;
  }else if(e==="nouvelle_version_locale")h=`<div class="q">Déjà sur le disque (nouvelle version importée directement)</div>${msgs}`;
  else if(e==="echec_a_reessayer")h=`<div class="q">${esc(s.message||"Échec passager")}</div>${s.prochain_essai?`<div class="n sub">Nouvel essai automatique vers ${hhmm(s.prochain_essai)}.</div>`:""}`;
  else if(e==="retour_en_cours")h=`<div class="q">Retour au streaming en cours…</div>${msgs}`;
  else if(e==="sur_le_disque"){
    const ep=s.episodes;
    h=`<div class="q">${ep&&c.episode==null?`${ep.sur_le_disque} épisode${ep.sur_le_disque>1?"s":""} sur ${ep.total} sur le disque`:`Sur le disque${s.date?" depuis le "+jour(s.date):""}`}</div>${msgs}`;
    if(s.peut_revenir)btn+=`<button class="sec" data-g="retour">Revenir au streaming</button>`;
    if(serie&&ep&&ep.sur_le_disque<ep.total&&c.episode==null)btn=`<button data-g="garder">Garder les autres épisodes</button>`+btn;
  }
  return `<div class="opt garde${e==="sur_le_disque"?" reco":""}" id="o-garder" data-e="${esc(e)}"><h4>${ic("hard-drive","l")} Garder sur le disque <small>copie locale, vérifiée</small></h4>${h}${pied}${btn?`<div class="btns">${btn}</div>`:""}</div>`;
}

function marquerEpisodes(s){
  const par=s.par_episode||{};
  document.querySelectorAll("#f-options .ep[data-ep]").forEach(r=>{
    r.querySelectorAll(".gst").forEach(x=>x.remove());
    const x=par[`${CTX.saison}:${r.dataset.ep}`];if(!x)return;
    const di=ic("hard-drive"),t=x.etat==="sur_le_disque"?di+" sur le disque":x.etat==="en_cours"?`${di} ${x.pct!=null?Math.round(x.pct)+" %":"copie…"}`:
      x.etat==="echec_definitif"?di+" échec":x.etat==="retour_en_cours"?di+" retour…":di+" en attente";
    const z=r.querySelector(".tt span");if(z)z.insertAdjacentHTML("afterend",` <span class="gst">${t}</span>`);
  });
}

async function rafraichir(){
  const c=CTX;                                                   // lot Fiable (26/12) : la fiche peut se fermer (CTX=null) ou changer pendant l'attente
  if(!c||!document.getElementById("f-options")||!$("#fiche").open)return;
  let s;try{s=await j(url(c))}catch(e){return}
  if(c!==CTX||!s||!$("#fiche").open)return;                     // fermée ou autre fiche : la réponse ne s'écrit nulle part
  const old=document.getElementById("o-garder");
  const h=carte(s,c);
  if(!(old&&old.__h===h)){                                       // leçon du 25/12 : rien n'est réécrit si le bloc n'a pas changé
    if(old)old.remove();
    if(h){
      if(c.type==="movie"){const g=document.querySelector("#f-options .choix");if(g)g.insertAdjacentHTML("beforeend",h)}
      else{const z=document.querySelector("#f-options .saisons");if(z)z.insertAdjacentHTML("afterend",h)}
      const n=document.getElementById("o-garder");if(n)n.__h=h;
    }
  }
  if(c.type==="tv")marquerEpisodes(s);
  clearTimeout(timer);
  if(ACTIFS.includes(s.etat)||Object.values(s.par_episode||{}).some(x=>ACTIFS.includes(x.etat)))timer=setTimeout(rafraichir,5000);
}

/* appelé par options.js après chaque rendu du bloc (film : d.telecharger.fichier ; série : saison affichée, épisodes lus depuis AllDebrid) */
window.carteGarder=function(el,o,d){
  clearTimeout(timer);CTX=null;
  if(typeof profil!=="undefined"&&profil==="enfants")return;
  if(!o||!o.tmdb||(o.type!=="movie"&&o.type!=="tv"))return;
  if(o.type==="movie"){
    const f=(d.telecharger||{}).fichier;
    if(!f&&!(d.telecharger||{}).present)return;
    CTX={type:"movie",tmdb:+o.tmdb,titre:o.titre||d.titre||""};
  }else{
    if(d.saison==null||d.refuse)return;
    CTX={type:"tv",tmdb:+o.tmdb,saison:d.saison,titre:o.titre||d.titre||"",eps:d.episodes||[]};
    // un bouton par épisode lu depuis AllDebrid (provenance A) : même flux que la carte, sur l'épisode
    (d.episodes||[]).forEach(e=>{   // 22/12 : séries du Trident comprises (copie en place)
      const f=e.fichier;if(!f||f.provenance!=="A")return;
      const r=el.querySelector(`.ep[data-ep="${e.e}"] .bt`);
      if(r&&!r.querySelector(".gk"))r.insertAdjacentHTML("afterbegin",`<button class="gk" data-g="garder-ep" data-e="${e.e}" title="Garder sur le disque" aria-label="Garder l'épisode ${e.e} sur le disque">${ic("hard-drive")}</button>`);
    });
  }
  rafraichir();
};

document.addEventListener("click",async ev=>{
  const b=ev.target.closest("[data-g]");if(!b||!CTX)return;
  ev.preventDefault();
  const C0=CTX,a=b.dataset.g,nom=C0.titre||"ce titre";           // lot Fiable : le titre touché et confirmé, même si la fiche est refaite ou fermée pendant la confirmation
  if(a==="retour"){
    if(!await confirmerPage("La copie locale part dans la corbeille (14 jours) et le titre redevient un lien de lecture.\n\nRevenir au streaming pour « "+nom+" » ?"))return;
    await poster(C0,"retour",b);
  }else if(a==="garder-ep"){
    const c=Object.assign({},C0,{episode:+b.dataset.e});
    const ep=(C0.eps||[]).find(x=>x.e===c.episode),f=ep&&ep.fichier;
    if(!await confirmerPage(`Garder « ${nom} » S${String(c.saison).padStart(2,"0")}E${String(c.episode).padStart(2,"0")} sur le disque ?\n${f&&f.taille_txt?f.taille_txt+". ":""}Copie à l'identique, vérifiée ; elle se met en pause pendant les lectures sur la télé.`))return;
    await poster(c,"garder",b);
  }else{
    const s=await j(url(C0)).catch(()=>({}));
    const t=s.taille_txt?`${s.taille_txt}, ${s.duree_txt||""}`:"";
    if(!await confirmerPage(`Garder « ${nom} »${C0.type==="tv"?" (saison "+C0.saison+")":""} sur le disque ?\n${t?t+"\n":""}Copie à l'identique, vérifiée ; elle se met en pause pendant les lectures sur la télé.`))return;
    await poster(C0,"garder",b);
  }
  clearTimeout(timer);timer=setTimeout(rafraichir,800);   // rafraichir ne fait rien si la fiche est fermée entre-temps
});
$("#fiche").addEventListener("close",()=>{clearTimeout(timer);CTX=null});
})();
