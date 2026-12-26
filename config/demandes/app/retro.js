/* retro.js : « Ta rétrospective » (façon Wrapped) et « Santé des fichiers » dans l'onglet Bilan (19/12/2026, chantier collections-20261219).
   Chargé après page.html ; s'accroche à chargerBilan (fonction globale). Données : GET /w/retro, /w/integrite (retro.py), lecture seule.
   Partage : image PNG dessinée dans le navigateur (canvas), envoyée par le menu de partage du téléphone ou téléchargée. */
"use strict";
(function(){
  const bilan=document.getElementById("vue-bilan");if(!bilan)return;
  const css=`
  .wr-hero{border-radius:18px;padding:18px;color:#fff;background:linear-gradient(135deg,#5b2bd1 0%,#c2185b 55%,#ff8f00 100%);box-shadow:var(--ombre);margin:6px 0 12px}
  .wr-hero .p{font-size:14px;opacity:.9;text-transform:uppercase;letter-spacing:.08em}
  .wr-hero .h{font-size:40px;font-weight:800;line-height:1.05;margin:6px 0;font-variant-numeric:tabular-nums}
  .wr-hero .l{font-size:16px;opacity:.95}
  .wr-cartes{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:12px}
  .wr-c{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:12px 14px;min-width:0}
  .wr-c h4{margin:0 0 8px;font-size:12px;text-transform:uppercase;letter-spacing:.06em;color:var(--dim)}
  .wr-c ol{margin:0;padding-left:1.3em}.wr-c li{margin:3px 0}.wr-c li small{color:var(--dim)}
  .wr-aff{display:flex;gap:8px;overflow-x:auto;scrollbar-width:none}.wr-aff figure{margin:0;flex:none;width:74px;text-align:center;font-size:12px;color:var(--dim)}
  .wr-aff img,.wr-aff .vide-a{width:74px;height:111px;object-fit:cover;border-radius:8px;display:block;background:var(--card2)}
  .wr-aff .vide-a.m-teinte{background:hsl(var(--h) 22% 13%);color:#F2EEE6;display:flex;align-items:flex-end;padding:6px;box-sizing:border-box}
  .wr-aff .vide-a.m-teinte b{font-size:12px;font-weight:600;line-height:1.2;display:-webkit-box;-webkit-line-clamp:4;-webkit-box-orient:vertical;overflow:hidden}
  html[data-theme="clair"] .wr-aff .vide-a.m-teinte{background:hsl(var(--h) 24% 82%);color:#15100A}
  .wr-aff figcaption{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-top:3px}
  .wr-gros{font-size:28px;font-weight:800}
  .wr-hero .m{margin-top:10px;padding-top:10px;border-top:1px solid var(--s3,var(--line));font-size:14px;color:var(--t2,var(--dim))}
  .wr-src{font-size:14px;color:var(--dim);margin:10px 0 0}.wr-src b{color:var(--txt)}
  .wr-barre{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:4px 0 8px}
  .wr-barre select{font:inherit;min-height:40px;border-radius:10px;border:1px solid var(--line);background:var(--card);color:var(--txt);padding:4px 10px}
  .sf-prog{height:10px;border-radius:6px;background:var(--line);overflow:hidden;margin:6px 0}.sf-prog b{display:block;height:100%;background:var(--ok)}
  .sf-cpt{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0}.sf-cpt span{background:var(--card);border:1px solid var(--line);border-radius:999px;padding:3px 10px;font-size:14px}
  .sf-cpt span.z{color:var(--dim)}.sf-cpt b{font-variant-numeric:tabular-nums}
  .sf-p{background:var(--card);border:1px solid var(--line);border-left:4px solid var(--warn);border-radius:10px;padding:8px 10px;margin:8px 0;display:flex;gap:10px;align-items:flex-start}
  .sf-p.g1{border-left-color:var(--bad)}.sf-p.g3{border-left-color:var(--info)}
  .sf-p .c{flex:1;min-width:0}.sf-p .t{font-weight:700;overflow-wrap:anywhere}.sf-p .s{color:var(--dim);font-size:14px;overflow-wrap:anywhere}.sf-p .pr{font-size:14px;margin-top:3px}
  .wr-qui{margin:0;padding:3px;flex:none}.wr-qui button{min-height:40px;padding:0 14px}.wr-perso{color:var(--t2,var(--dim));font-size:14px;margin:6px 0 12px}
  .sf-nv{background:var(--accent);color:var(--accent-txt);border-radius:6px;font-size:12px;font-weight:800;padding:1px 6px;margin-left:6px}`;
  const st=document.createElement("style");st.textContent=css;document.head.appendChild(st);

  const s1=document.createElement("section");s1.id="s-retro";
  s1.innerHTML=`<h2>Ta rétrospective</h2><div class="wr-barre"><div class="d-seg wr-qui" role="radiogroup" aria-label="Bilan de"><button type="button" role="radio" data-wr-vue="profil" aria-checked="true">Moi</button><button type="button" role="radio" data-wr-vue="foyer" aria-checked="false">Foyer</button></div><select id="wr-per" aria-label="Période"></select><button type="button" id="wr-part" class="puce">Partager en image</button></div><div id="wr-corps"><p class="vide">Chargement…</p></div>`;
  bilan.insertBefore(s1,bilan.firstElementChild);
  const s2=document.createElement("section");s2.id="s-sante-f";
  s2.innerHTML=`<h2>Santé des fichiers<span class="n" id="c-sf"></span></h2><div id="sf-corps"><p class="vide">Chargement…</p></div>`;
  bilan.insertBefore(s2,document.getElementById("b-sante"));

  let W=null,SF=null,PER="",TOUT_SF=false,VUE_W=(()=>{try{return localStorage.getItem("bilan-vue")==="foyer"?"foyer":"profil"}catch(e){return "profil"}})();
  /* pwa-suite-20261224 : Bilan du profil actif (« Moi ») ou du foyer (tous les profils additionnés) */
  const majQui=()=>{const P=window.profilActif&&window.profilActif();const m=s1.querySelector('[data-wr-vue="profil"]');if(m)m.textContent=W&&W.vue==="profil"&&W.qui_nom||(P?P.nom:"Moi");
    s1.querySelectorAll("[data-wr-vue]").forEach(b=>b.setAttribute("aria-checked",String(b.dataset.wrVue===VUE_W)))};
  s1.querySelector(".wr-qui").addEventListener("click",e=>{const b=e.target.closest("[data-wr-vue]");if(!b||b.dataset.wrVue===VUE_W)return;VUE_W=b.dataset.wrVue;
    try{localStorage.setItem("bilan-vue",VUE_W)}catch(x){}majQui();$("#wr-corps").innerHTML=`<p class="vide">Chargement…</p>`;chargerW()});
  majQui();
  const pct=v=>v==null?"—":v+" %";
  const teinteT=t=>{let h=0;for(const c of String(t||""))h=(h*31+c.charCodeAt(0))%360;return h};   /* revue design n° 10 : cadre teinté d'après le titre */
  function affiches(l,cle){return l.length?`<div class="wr-aff">${l.map(x=>`<figure>${urlOk(x.poster)?`<img src="${esc(x.poster)}" alt="" loading="lazy">`:`<span class="vide-a m-teinte" style="--h:${teinteT(x.titre)}"><b>${esc(x.titre)}</b></span>`}<figcaption title="${esc(x.titre)}">${esc(x.titre)}</figcaption><figcaption>${esc(cle(x))}</figcaption></figure>`).join("")}</div>`:`<p class="detail wr-vide">Rien sur la période.</p>`}
  function liste(l,f){return l.length?`<ol>${l.map(x=>`<li>${esc(x.nom)} <small>${esc(f(x))}</small></li>`).join("")}</ol>`:`<p class="detail wr-vide">Rien sur la période.</p>`}
  /* « regardé à la télé » et « marqué vu » (geste ou note, sans séance) : deux comptes, jamais mélangés */
  const pl=(n,m)=>n+" "+m+(n>1?"s":""),compte=o=>[o&&+o.films?pl(+o.films,"film"):"",o&&+o.episodes?pl(+o.episodes,"épisode"):""].filter(Boolean).join(" et ");
  const vueTele=()=>W.tele||{films:W.n_films,episodes:W.n_episodes},marques=()=>W.marques||{};
  const filmsTele=()=>(W.films||[]).filter(x=>x.tele!==0||x.heures>=.2),seriesTele=()=>(W.series||[]).filter(x=>x.tele!==0||x.heures>=.2);
  const sousFilm=x=>x.fois>1?x.fois+" fois":x.duree||"vu à la télé",sousSerie=x=>{const n=x.tele==null?x.episodes:x.tele;return n?n+" ép.":x.duree||""};
  function hero(){
    const t=compte(vueTele()),m=compte(marques()),mes=+W.heures>0,g=W.genres&&W.genres[0]?" · surtout "+W.genres[0].nom:"",j=t?" · "+pl(+W.jours_actifs||1,"jour"):"";
    const gros=mes?W.duree:t||(m?"Rien à la télé":"Rien pour l'instant"),sous=mes?"devant la télé"+(t?" · "+t:"")+j+g:t?"à la télé"+j+", temps pas mesuré":"";
    return `<div class="h">${esc(gros)}</div>${sous?`<div class="l">${esc(sous)}</div>`:""}${m?`<div class="m">${esc(m.replace(/^./,x=>x.toUpperCase()))} marqués vus à la main ou notés : comptés à part, sans temps.</div>`:""}`}
  function rendreW(){
    const C=$("#wr-corps");
    if(!W||W.absent){s1.hidden=true;return}s1.hidden=false;majQui();
    const sel=$("#wr-per");sel.innerHTML=(W.periodes||[]).map(p=>`<option value="${esc(p.cle)}" ${p.cle===W.periode?"selected":""}>${esc(p.libelle)}${+p.heures?` · ${String(p.heures).replace(".",",")} h`:""}</option>`).join("")||`<option>${esc(W.libelle)}</option>`;
    const P=W.parts||{},so=W.soiree;
    const mes=W.heures_mesurees,rec=W.heures_reconstituees;
    C.innerHTML=`<div class="wr-hero"><div class="p">${esc(W.type==="mois"?W.libelle:W.libelle.replace("l'année","Année"))}</div>${hero()}</div>
      ${W.perso?`<p class="wr-perso">${esc(W.vue==="foyer"?"Le foyer":W.qui_nom||"")} : ${W.perso.notes.adore} « J'adore » · ${W.perso.notes.aime} « J'aime » · ${W.perso.notes.naime} « Je n'aime pas » · ${W.perso.demandes} demande${W.perso.demandes>1?"s":""} sur la période</p>`:""}
      <div class="wr-cartes">
        <div class="wr-c"><h4>Films regardés à la télé</h4>${affiches(filmsTele(),sousFilm)}</div>
        <div class="wr-c"><h4>Séries regardées à la télé</h4>${affiches(seriesTele(),sousSerie)}</div>
        <div class="wr-c"><h4>Marqués vus, sans temps compté</h4>${affiches(marques().titres||[],x=>x.type==="tv"?x.marques+" ép.":"Film")}</div>
        <div class="wr-c"><h4>Réalisateurs les plus vus</h4>${liste(W.realisateurs||[],x=>String(x.heures).replace(".",",")+" h")}</div>
        <div class="wr-c"><h4>Acteurs les plus vus</h4>${liste(W.acteurs||[],x=>String(x.heures).replace(".",",")+" h")}</div>
        <div class="wr-c"><h4>Genres dominants</h4>${(W.genres||[]).length?`<div class="jauges">${W.genres.map(g=>`<div class="jauge"><span>${esc(g.nom)}</span><i><b style="width:${+g.pct}%"></b></i><em>${+g.pct} %</em></div>`).join("")}</div>`:`<p class="detail wr-vide">Rien sur la période.</p>`}</div>
        <div class="wr-c"><h4>Image et son (part du temps)</h4>${[P.k4,P.dv,P.atmos].every(v=>v==null)?`<p class="detail wr-vide">Rien sur la période.</p>`:`<div class="jauges">${[["4K",P.k4],["Dolby Vision",P.dv],["Atmos",P.atmos]].map(([n,v])=>`<div class="jauge"><span>${n}</span><i><b style="width:${+v||0}%"></b></i><em>${pct(v)}</em></div>`).join("")}</div>`}</div>
        <div class="wr-c"><h4>Plus longue soirée</h4>${so?`<div class="wr-gros">${esc(so.duree)}</div><div>${esc(so.date_txt)}${so.horaire?" · "+esc(so.horaire):""}</div><div class="detail">${esc((so.titres||[]).join(" · "))}</div><div class="detail">${so.mesure?"Mesurée (journal de la station)":"Reconstituée : additionne les titres vus ce jour-là (heure inconnue)"}</div>`:`<p class="detail wr-vide">Rien sur la période.</p>`}</div>
        <div class="wr-c"><h4>Sagas</h4>${(W.sagas||[]).length?`<ol>${W.sagas.map(s=>`<li>${esc(s.nom)} <small>${s.titres.length} film${s.titres.length>1?"s":""} : ${esc(s.titres.join(", "))}</small></li>`).join("")}</ol>`:`<p class="detail">Aucune saga sur la période.</p>`}</div>
        <div class="wr-c"><h4>Séries terminées</h4>${(W.series_terminees||[]).length?`<ol>${W.series_terminees.map(s=>`<li>${esc(s.titre)} <small>${s.episodes} ép. · ${esc(s.statut)}</small></li>`).join("")}</ol>`:`<p class="detail">Aucune sur la période.</p>`}</div>
        <div class="wr-c"><h4>Séries abandonnées</h4>${(W.series_abandonnees||[]).length?`<ol>${W.series_abandonnees.map(s=>`<li>${esc(s.titre)} <small>${s.vus}/${s.total} · dernière fois le ${esc(s.der)}</small></li>`).join("")}</ol>`:`<p class="detail">Aucune (une série compte comme abandonnée après 60 jours sans lecture).</p>`}</div>
      </div>
      <p class="wr-src">${rec?`<b>Mesuré</b> ${String(mes).replace(".",",")} h · <b>D'après la télé</b> ${String(rec).replace(".",",")} h. `:""}${W.mesure_depuis?"Temps mesuré depuis le "+esc(W.mesure_depuis)+".":"Aucune séance mesurée pour l'instant."} ${esc(W.methode||"")}</p>`;
  }
  const CAT_G={1:"g1",2:"g2",3:"g3"};
  function rendreSF(){
    const C=$("#sf-corps");
    if(!SF||SF.absent){s2.hidden=true;return}s2.hidden=false;
    if(!SF.pret&&!SF.progression){C.innerHTML=`<p class="vide">${esc(SF.message||"Pas encore de contrôle.")}</p>`;return}
    const p=SF.progression||{},dn=p.derniere_nuit||{},pb=SF.problemes||[];
    const nT=Number.isFinite(SF.n_a_traiter)?SF.n_a_traiter:pb.filter(x=>x.niveau==="a-traiter").length,nS=Number.isFinite(SF.n_signalements)?SF.n_signalements:pb.length;
    $("#c-sf").textContent=nT?" "+nT:"";   /* lot Cohérence (2.8) : ce qui est à traiter ; la liste est plafonnée, le total est dit */
    const vis=TOUT_SF?pb:pb.slice(0,12);
    C.innerHTML=`<p class="sous">Chaque nuit, la station vérifie un lot de fichiers : lisibles (liens de lecture, début, milieu, fin), durée comparée à la fiche du film, pistes audio et sous-titres selon tes règles, sous-titres décalés, doublons. Rien n'est jamais corrigé tout seul.</p>
      <div class="detail">${+p.controles} / ${+p.total} fichiers contrôlés (${+p.pct} %)${dn.debut_txt?" · dernière nuit : "+(+dn.fichiers)+" fichier(s), "+String(dn.go_lus||0).replace(".",",")+" Go lus, "+esc(dn.arret||""):""}</div>
      <div class="sf-prog" role="progressbar" aria-valuenow="${+p.pct}" aria-valuemin="0" aria-valuemax="100" aria-label="Progression du contrôle"><b style="width:${+p.pct}%"></b></div>
      ${nS?`<p class="detail"><b>${nT} à traiter</b>, ${Math.max(0,nS-nT)} pour information : ${nS} signalements en tout.</p>`:""}
      <div class="sf-cpt">${(SF.compteurs||[]).map(c=>`<span class="${c.n?"":"z"}">${esc(c.txt)} <b>${+c.n}</b></span>`).join("")}</div>
      ${vis.length?vis.map(x=>{const k=x.tmdb?garder({type:x.type==="movie"?"movie":"tv",tmdb:+x.tmdb,titre:(x.titre||"").replace(/ S\d+E\d+$/,""),_m:"sante"}):"";
        return `<div class="sf-p ${CAT_G[x.gravite]||""}"><div class="c"><div class="t">${esc(x.titre||"")}${x.nouveau?`<span class="sf-nv">nouveau</span>`:""}</div><div class="s">${esc(x.cat_txt)} : ${esc(x.texte)}</div>${x.proposition?`<div class="pr">Proposition : ${esc(x.proposition)}</div>`:""}${x.fichier?`<div class="s">${esc(x.fichier)}</div>`:""}</div>${k?`<button data-a="fiche" data-k="${k}">Fiche</button>`:""}</div>`}).join("")
        +(pb.length>12&&!TOUT_SF?`<button type="button" class="puce" id="sf-tout">${nS>pb.length?`Voir les ${pb.length} premiers sur ${nS}`:`Voir les ${pb.length} signalements`}</button>`:"")
        :`<p class="vide">${p.controles?"Aucun problème trouvé dans les fichiers contrôlés.":"Premier contrôle la nuit prochaine (01:15)."}</p>`}
      <p class="detail">${esc(SF.regles||"")}. ${esc(SF.garde_fous||"")} Sous-titres : la synchronisation automatique des sous-titres est activée pour les nouveaux téléchargements ; un sous-titre signalé décalé se resynchronise depuis le gestionnaire de sous-titres de la station (bouton « Synchroniser » du titre).</p>`;
  }
  async function chargerW(){
    try{W=await j("/w/retro?profil="+profil+(PER?"&periode="+encodeURIComponent(PER):"")+(VUE_W==="foyer"?"&vue=foyer":""))}catch(e){$("#wr-corps").innerHTML=`<p class="vide">Rétrospective indisponible pour l'instant.</p>`;return}
    rendreW();
  }
  async function chargerSF(){
    try{SF=await j("/w/integrite?profil="+profil)}catch(e){$("#sf-corps").innerHTML=`<p class="vide">Rapport indisponible pour l'instant.</p>`;return}
    rendreSF();
  }
  $("#wr-per").addEventListener("change",e=>{PER=e.target.value;chargerW()});
  document.addEventListener("click",e=>{if(e.target.closest("#sf-tout")){TOUT_SF=true;rendreSF()}});

  /* partage en image (canvas 1080 x 1350, couleurs fixes, aucune donnée envoyée ailleurs que par le partage choisi) */
  function lignes(ctx,txt,x,y,larg,h){const mots=String(txt).split(" ");let l="";for(const m of mots){const t=l?l+" "+m:m;if(ctx.measureText(t).width>larg&&l){ctx.fillText(l,x,y);y+=h;l=m}else l=t}if(l){ctx.fillText(l,x,y);y+=h}return y}
  $("#wr-part").addEventListener("click",async()=>{
    if(!W||W.absent)return;
    const c=document.createElement("canvas");c.width=1080;c.height=1350;const x=c.getContext("2d");
    const g=x.createLinearGradient(0,0,1080,1350);g.addColorStop(0,"#5b2bd1");g.addColorStop(.55,"#c2185b");g.addColorStop(1,"#ff8f00");x.fillStyle=g;x.fillRect(0,0,1080,1350);
    x.fillStyle="#fff";x.font="600 44px system-ui,sans-serif";x.fillText(("Ma rétrospective · "+(W.type==="mois"?W.libelle:W.libelle.replace("l'année","année"))).toUpperCase(),70,120);
    x.font="800 190px system-ui,sans-serif";const vt=compte(vueTele()),mq=compte(marques());x.fillText(+W.heures>0?W.duree:vt?"À la télé":"Vus",62,330);
    x.font="500 46px system-ui,sans-serif";let y=lignes(x,[vt?vt+" à la télé, "+pl(+W.jours_actifs||1,"jour"):"",mq?mq+" marqués vus":""].filter(Boolean).join(" · ")||"Rien pour l'instant",70,410,940,58);
    const bloc=(titre,items)=>{if(!items.length)return;y+=40;x.font="700 38px system-ui,sans-serif";x.globalAlpha=.85;x.fillText(titre.toUpperCase(),70,y);x.globalAlpha=1;y+=58;x.font="600 46px system-ui,sans-serif";items.slice(0,3).forEach((t,i)=>{y=lignes(x,(i+1)+". "+t,70,y,940,56)})};
    bloc("Films",filmsTele().map(f=>f.titre));bloc("Séries",seriesTele().map(s=>s.titre+" ("+sousSerie(s)+")"));
    bloc("Genres",(W.genres||[]).map(g=>g.nom+" "+g.pct+" %"));
    if(W.soiree&&y<1180){y+=40;x.font="700 38px system-ui,sans-serif";x.globalAlpha=.85;x.fillText("PLUS LONGUE SOIRÉE",70,y);x.globalAlpha=1;y+=58;x.font="600 46px system-ui,sans-serif";y=lignes(x,W.soiree.duree+" · "+W.soiree.date_txt,70,y,940,56)}
    x.font="500 30px system-ui,sans-serif";x.globalAlpha=.8;x.fillText("Mes demandes · médiathèque de la maison",70,1300);x.globalAlpha=1;
    const blob=await new Promise(r=>c.toBlob(r,"image/png"));if(!blob){msg("Image impossible sur ce navigateur.");return}
    const f=new File([blob],"retrospective-"+W.periode+".png",{type:"image/png"});
    try{if(navigator.canShare&&navigator.canShare({files:[f]})){await navigator.share({files:[f],title:"Ma rétrospective"});return}}catch(err){if(err&&err.name==="AbortError")return}
    const a=document.createElement("a");a.href=URL.createObjectURL(blob);a.download=f.name;document.body.appendChild(a);a.click();setTimeout(()=>{URL.revokeObjectURL(a.href);a.remove()},2000);msg("Image enregistrée : "+f.name);
  });

  /* accroche : chargerBilan est appelée par la page à l'ouverture de l'onglet Bilan */
  const origine=window.chargerBilan;
  window.chargerBilan=async function(){const r=origine.apply(this,arguments);if(profil!=="enfants"){chargerW();chargerSF()}return r};
  if(typeof vueCour!=="undefined"&&vueCour==="bilan"&&profil!=="enfants"){chargerW();chargerSF()}
})();
