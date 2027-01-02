/* ou_en_es.js : vague 3, lot 9 (26/12, agent téléphone), sorti de la fin de vus.js à l'intégration du 27/12 (premier paquet sous 170 Ko
   compressés) ; chargé au second paquet, juste après l'affichage. Code inchangé ; les fonctions de vus.js arrivent par window.vusInterne.
   Une application rouverte après une lecture : la vérification passe 2,5 s après l'arrivée de ce fichier (au lieu de 2,5 s après l'ouverture). */
(function(){
"use strict";
const VI=window.vusInterne;if(!VI)return;
const {post,enfants,annulable,feuille,saisonCourante,rafraichirReprendre}=VI;
/* ---------- vague 3, lot 9 (26/12) : « Où en es-tu ? » après une lecture dans VLC ou Infuse ----------
   VLC (x-success : « une fois la lecture finie ») et Infuse (x-success : à la fin ou à la fermeture du lecteur, avec la position) savent rappeler
   une adresse, mais sur iPhone une adresse web rappelée s'ouvre dans Safari, pas dans l'application posée sur l'écran d'accueil (stockage à part) :
   on ne s'y fie pas. Ici : un repère est gardé sur ce téléphone quand on touche « Ouvrir dans VLC / Infuse » ; au retour dans l'application plus de
   5 minutes plus tard (24 h au plus), UNE feuille : « Fini » (le « vu » existant, annulable), « Pas fini, je reprendrai » (dans Reprendre, sans
   position), « Plus tard » (redemandé au retour suivant, deux fois au plus). Rien n'est envoyé à la box par ce bloc. Profil Enfants : rien
   (l'état « vu » ne leur est pas ouvert : vus.py, 403). Aucune écriture dans la page au repos : seulement des écoutes. */
{const CLE="ou-en-es",MIN_MS=5*60e3,MAX_MS=24*3600e3;let FO=null,montre=0;
 const prevFO=window.apresFiche;window.apresFiche=o=>{if(prevFO)prevFO(o);FO=o&&o.tmdb?{type:o.type,tmdb:+o.tmdb,titre:o.titre||o.title||""}:null};
 {const d=document.getElementById("fiche"),o=window.derniereFiche;if(d&&d.open&&o&&o.tmdb)FO={type:o.type,tmdb:+o.tmdb,titre:o.titre||o.title||""}}   /* 02/01/2027 : fiche ouverte avant ce script */
 const qui=()=>{try{return (window.profilActif&&window.profilActif().id)||profil}catch(e){return profil}};
 const lire=()=>{try{return JSON.parse(localStorage.getItem(CLE)||"null")}catch(e){return null}};
 const garder=m=>{try{m?localStorage.setItem(CLE,JSON.stringify(m)):localStorage.removeItem(CLE)}catch(e){}};
 document.addEventListener("click",ev=>{
   const a=ev.target.closest("[data-vlc-ouvrir]");if(!a||enfants()||!FO)return;
   const el=a.closest(".tel"),z=a.closest(".lect");let d={};try{d=JSON.parse(z&&z.dataset.d||"{}")}catch(e){}
   const m={type:FO.type,tmdb:FO.tmdb,titre:FO.titre,app:a.dataset.vlcOuvrir==="Infuse"?"Infuse":"VLC",t:Date.now(),profil:qui(),relance:0};
   if(FO.type==="tv"){
     const x=/S(\d{1,3})E(\d{1,4})/i.exec(d.titre||""),c=el&&/^ep(\d+)$/.exec(el.dataset.cle||"");
     if(x){m.s=+x[1];m.e=+x[2]}else if(c&&saisonCourante()!=null){m.s=saisonCourante();m.e=+c[1]}else return;   // épisode inconnu : on ne demande rien
   }
   garder(m);
 },true);
 const lib=m=>m.type==="tv"?`${m.titre?m.titre+" ":""}S${m.s} · É${m.e}`:`« ${m.titre||"ce film"} »`;
 const ilya=ms=>{const n=Math.round(ms/60e3);return n<60?`${n} min`:`${Math.floor(n/60)} h${n%60?" "+String(n%60).padStart(2,"0"):""}`};
 const cible=m=>({type:m.type,tmdb:m.tmdb,titre:m.titre,saison:m.type==="tv"?m.s:null,episode:m.type==="tv"?m.e:null});
 async function fini(m){
   const r=await post("/w/vus/marquer",Object.assign(cible(m),{portee:m.type==="tv"?"episode":"film",action:"vu",depuis:"telephone"}));
   if(!r.ok){msg(r.message||"Refusé.","err");return}
   post("/w/vus/telephone",Object.assign(cible(m),{choix:"retirer"}));
   annulable(`${lib(m)} marqué vu${r.attente?" · envoyé à la télé dès qu'elle est libre":""}.`,async()=>{
     const a=r.id?await post("/w/vus/annuler",{id:r.id}):await post("/w/vus/marquer",Object.assign(cible(m),{portee:m.type==="tv"?"episode":"film",action:"nonvu"}));
     msg(a.message||"Fait.",a.ok?"ok":"err");rafraichirReprendre()});
   rafraichirReprendre();
 }
 async function pasFini(m){
   const r=await post("/w/vus/telephone",Object.assign(cible(m),{choix:"pas_fini"}));
   if(!r.ok){msg(r.message||"Refusé.","err");return}
   annulable(`${lib(m)} : dans Reprendre (commencé sur le téléphone).`,async()=>{const a=await post("/w/vus/telephone",Object.assign(cible(m),{choix:"retirer"}));msg(a.ok?"Retiré de Reprendre.":a.message||"Échec.",a.ok?"ok":"err");if(typeof chargerReprendre==="function")chargerReprendre()});
   if(typeof chargerReprendre==="function")chargerReprendre();
 }
 function verifier(){
   const m=lire();if(!m||!m.t)return;
   const age=Date.now()-m.t;
   if(enfants()||m.profil!==qui()||age<MIN_MS||age>MAX_MS||!m.tmdb){garder(null);return}   // ouvert puis refermé en moins de 5 min, trop vieux, autre profil : rien
   if(Date.now()-montre<30000)return;   // une seule feuille par retour
   montre=Date.now();garder(null);
   feuille(`Où en es-tu de ${lib(m)}\u00a0?`,`${esc(`Ouvert dans ${m.app} il y a ${ilya(age)}.`)}`,[
     {ic:"circle-check",l:"Fini",sous:"marqué vu, annulable",fn:()=>fini(m)},
     {ic:"bookmark",l:"Pas fini, je reprendrai",sous:"dans Reprendre, sans position",fn:()=>pasFini(m)},
     {ic:"hourglass",l:"Plus tard",sous:"redemandé au prochain retour",fn:()=>{if((m.relance||0)<2)garder(Object.assign({},m,{relance:(m.relance||0)+1}))}}]);
 }
 document.addEventListener("retour-app",verifier);
 setTimeout(verifier,2500);   // application rouverte après avoir été fermée par l'iPhone pendant la lecture
 window.ouEnEsVerifier=verifier;   // essais
}
})();
