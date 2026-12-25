/* pwa-suite-20261224 (lot 5) : « Ton guide », un mode d'emploi d'une page par personne (REVUE-SEMAINE-20261224 § 6 n° 10).
   Trois guides selon le profil actif : le titulaire (tout, dont la station), un autre adulte (demander, suivre, regarder), un profil enfant
   (choisir, regarder, dire si on a aimé). Aucun prénom écrit ici : le nom vient du registre des profils (/w/profils, déjà lu par profils.js).
   Entrée : Réglages › Aide › « Ton guide ». Chaque ligne peut mener à la bonne fonction. Sans captures d'écran (à ajouter après l'essai sur l'iPhone). */
"use strict";
(function(){
const e_=s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const ic_=n=>`<svg class="ic" aria-hidden="true"><use href="#i-${n}"/></svg>`;
const clic=id=>()=>{const b=document.getElementById(id);if(b)b.click()};
const rech=()=>{if(window.designRecherche)window.designRecherche.ouvrir()};
const reg=()=>{if(window.designReglages)window.designReglages()};
function moi(){
  let p=null;try{const r=JSON.parse(localStorage.getItem("profils-reg")||"null");const id=window.QUI||localStorage.getItem("qui");p=r&&(r.profils||[]).find(x=>x.id===id)||null}catch(e){}
  const enf=document.body.classList.contains("enfants")||(p&&p.enfant);
  return {nom:p&&p.nom||"",genre:enf?"enfant":(p&&p.id==="parent")?"titulaire":"adulte"};
}
/* une entrée : icône, question, étapes, bouton facultatif */
const ENFANT=[
 {i:"house",q:"Choisir quoi regarder",p:["Sur l'Accueil, fais glisser les affiches avec le doigt.","Touche une affiche pour voir l'histoire et la durée."]},
 {i:"tv",q:"Le regarder sur la télé",p:["Dans la fiche, touche « Regarder ».","La télé lance le film ; la télécommande de la page sert à mettre en pause."],b:"Ouvrir la télécommande",f:clic("tv-pastille")},
 {i:"heart",q:"Dire si tu as aimé",p:["Dans la fiche, touche « J'aime » ou « J'adore » (ou « Je n'aime pas »).","Les idées de l'Accueil suivent tes goûts."]},
 {i:"search",q:"Chercher un dessin animé",p:["Touche la loupe et écris quelques lettres du titre."],b:"Chercher",f:rech},
];
const ADULTE=[
 {i:"search",q:"Demander un film ou une série",p:["Touche la loupe, écris le titre, ouvre la fiche.","Touche « Demander » : la station cherche la meilleure version et prévient quand c'est prêt."],b:"Chercher",f:rech},
 {i:"hourglass",q:"Savoir où en est une demande",p:["Accueil › En cours : touche la ligne.","La feuille dit l'étape et ce que la station fait seule."]},
 {i:"tv",q:"Regarder sur la télé",p:["Dans la fiche, touche « Regarder » : la box lance la lecture.","Langue, sous-titres et pause : bouton TV de la barre du bas."],b:"Ouvrir la télécommande",f:clic("tv-pastille")},
 {i:"smartphone",q:"Regarder sur ce téléphone",p:["Dans la fiche, rubrique « Sur ce téléphone » : regarder ici, ou ouvrir dans VLC.","Le fichier est toujours l'original, en pleine qualité."]},
 {i:"bookmark",q:"Garder une idée pour plus tard",p:["Dans la fiche, touche « Ma liste ».","Elle apparaît sur l'Accueil, rayon « Ma liste »."]},
 {i:"heart",q:"Noter ce que tu as vu",p:["Dans la fiche : « Je n'aime pas », « J'aime » ou « J'adore ».","Les suggestions « Pour toi » suivent tes notes, et seulement les tiennes."]},
 {i:"user-round",q:"Changer de profil",p:["Touche le rond du profil en haut à droite et choisis le tien."],b:"Changer de profil",f:clic("d-avatar")},
];
const TITULAIRE=ADULTE.concat([
 {i:"hard-drive",q:"Garder un titre sur le disque",p:["Fiche › « Garder sur le disque » : copie à l'identique, vérifiée.","Réglages › « Ma façon de regarder » : « Mes favoris sur le disque » garde tout seul ce que tu notes « J'adore »."],b:"Ouvrir les Réglages",f:reg},
 {i:"circle-check",q:"Voir ce que la station a décidé",p:["Réglages › « La station » : l'état en une phrase.","« Journal des décisions » : ce qui a été pris, remplacé ou refusé, et pourquoi."],b:"Ouvrir les Réglages",f:reg},
 {i:"users",q:"Gérer les profils du foyer",p:["Réglages › Profil : ajouter, renommer ou retirer un profil.","Un profil marqué enfant ne voit que les titres familiaux."],b:"Ouvrir les Réglages",f:reg},
]);
function ouvrir(){
  const F=window.designFeuille;if(!F)return;
  const m=moi(),L=m.genre==="enfant"?ENFANT:m.genre==="titulaire"?TITULAIRE:ADULTE;
  const f=F("d-guide",m.nom?"Le guide de "+m.nom:"Ton guide");f.classList.add("d-aux");
  const c=f.querySelector(".d-feuille-c")||f;
  c.innerHTML=`<p class="d-note">${m.genre==="enfant"?"Tout ce qu'il faut pour regarder tranquille.":"L'essentiel, sur une page. Touche une question pour voir les étapes."}</p>
    <div class="d-liste d-cf">${L.map((x,i)=>`<details${i===0?" open":""}><summary>${ic_(x.i)}<span>${e_(x.q)}</span></summary><ol>${x.p.map(p=>`<li>${e_(p)}</li>`).join("")}</ol>${x.b?`<div class="d-cf-bt"><button type="button" data-gd="${i}">${e_(x.b)}</button></div>`:""}</details>`).join("")}</div>`;
  c.onclick=ev=>{const b=ev.target.closest("[data-gd]");if(!b)return;const x=L[+b.dataset.gd];f.close();setTimeout(()=>x&&x.f&&x.f(),60)};
  if(!f.open)f.showModal();
}
/* symboles Lucide (ISC) absents du sprite */
document.body.insertAdjacentHTML("beforeend",`<svg xmlns="http://www.w3.org/2000/svg" width="0" height="0" style="position:absolute" aria-hidden="true">
<symbol id="i-users" viewBox="0 0 24 24"><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/></symbol>
<symbol id="i-book-open" viewBox="0 0 24 24"><path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z"/><path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z"/></symbol></svg>`);
window.guideOuvrir=ouvrir;
/* entrée dans Réglages › Aide */
new MutationObserver(()=>{
  const f=document.querySelector("dialog#d-reglages[open]");if(!f)return;
  const a=f.querySelector('[data-d-reg="aide"]');if(!a||f.querySelector("[data-gd-ouvrir]"))return;
  a.insertAdjacentHTML("beforebegin",`<button type="button" class="d-ligne" data-gd-ouvrir>${ic_("book-open")}<span class="d-lib">Ton guide<small>Le mode d'emploi, sur une page</small></span></button>`);
  f.querySelector("[data-gd-ouvrir]").addEventListener("click",ev=>{ev.stopPropagation();f.close();setTimeout(ouvrir,60)});
}).observe(document.body,{subtree:true,attributes:true,attributeFilter:["open"]});
})();
