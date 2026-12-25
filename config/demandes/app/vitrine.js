/* pwa-suite-20261224 : l'accueil redevient une vitrine (retour de jmorin : « trop axé ARTE », « moins quali qu'avant », arbitrage du 24/12) :
   - ordre d'un profil adulte : À la une ; En cours ; Reprendre ; Arrivés récemment ; Pour toi ; Vient de sortir ; Sagas ; À voir maintenant ; Bientôt ;
     Les plus regardés à la maison ; Documentaires ARTE (une rangée) ; puis en pied : Ton année, « À choisir » (lignes compactes), « À ton retour » (ligne).
     Rien d'outil au-dessus d'En cours, sauf la carte « Box en pause » (tv.js) quand la box l'est vraiment ;
   - tuiles comme le 22/12 : note, « % pour toi » et raison (deux lignes au plus, coupées au mot) ; « Bientôt » : pastille de date et ligne de sortie ;
   - rayons : compteur discret ; flèches ‹ › sur PC et tablette ; pas de (i) ;
   - fiche : la ligne des genres et la pastille « Gardé » remontent sous la méta.
   Ne fait que ranger et afficher : aucune requête. */
(function(){
document.head.insertAdjacentHTML("beforeend",`<style id="vitrine-style">
html body #vue-accueil .tuile .txt>.m{display:block!important;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;color:var(--t2)}
html body #vue-accueil .rangee .tuile .r{-webkit-line-clamp:2;line-clamp:2;color:var(--t3);font-style:normal;white-space:normal;overflow-wrap:normal;word-break:normal}
html body #vue-accueil #l-bientot .tuile .haut-g .bd.bientot,html body #vue-accueil #l-bientot .tuile .haut-g .bd.cinema:first-child{display:inline-block!important}
html body #vue-accueil section>h2>.n{display:inline!important;color:var(--t3);font-size:14px;font-weight:400;margin-left:6px}
html body #vue-accueil section>h2>.d-aide{display:none!important}
@media(min-width:700px){html body .d-rang>button.d-fl{display:grid}}
@media(max-width:899px){
 html body #f-corps .fiche-in .meta+.meta{order:2}
 html body #f-corps #nt-statut{order:2;margin-top:6px}
}
/* revue design n° 3 : « À la une » sur téléphone : dégradé opaque plus tôt (le titre ne se pose plus sur le titre imprimé de l'affiche) */
@media(max-width:699px){html body #d-une .d-une-img::after{height:62%!important;background:linear-gradient(to bottom,transparent 0,rgba(0,0,0,.72) 38%,#000 62%)!important}}
</style>`);
const ORDRE=["d-une","box-retour","ac-envie","s-encours","s-reprendre","s-suite","s-nouveau","s-recents","ac-rayons","s-maliste","s-coll","s-vient","filtres","s-pourtoi","s-dispo","s-bientot","s-sagas","s-top","s-anoter","s-arte",
  "rc-carte","s-retro","s-choisir","s-sante-f","retour-carte","s-dm-rappel"];   /* lot 1 (barre du bas) : rappel des demandes en dernier */
const rang=new Map(ORDRE.map((x,i)=>[x,i]));
function cle(el){return el.id||(el.classList&&el.classList.contains("filtres")?"filtres":"")}
let occupe=false;
function ranger(){
  const acc=document.getElementById("vue-accueil");if(!acc||occupe)return;
  const enfants=[...acc.children];
  /* un élément inconnu suit l'élément connu qui le précède (sa place relative ne change pas) */
  let r=-1;const L=enfants.map((el,i)=>{const k=cle(el);if(rang.has(k))r=rang.get(k);return {el,r:rang.has(k)?rang.get(k):r+0.5,i}});
  const tri=[...L].sort((a,b)=>a.r-b.r||a.i-b.i);
  if(tri.every((x,i)=>x.el===enfants[i]))return;
  occupe=true;
  try{const y=scrollY;tri.forEach(x=>acc.appendChild(x.el));if(scrollY!==y)scrollTo(0,y)}finally{occupe=false}
}
let T=0;const plus_tard=()=>{clearTimeout(T);T=setTimeout(ranger,30)};
function brancher(){
  const acc=document.getElementById("vue-accueil");if(!acc){setTimeout(brancher,300);return}
  new MutationObserver(()=>{if(!occupe)ranger()}).observe(acc,{childList:true});   /* lot 3 (n° 9) : rangé avant la peinture (micro-tâche), plus de saut */
  ranger();
}
brancher();

/* pwa-suite-20261224 (lot 1) : rayon « Ma liste » juste après « En cours », seulement s'il a des titres (rien sinon) */
async function maListe(){
  const acc=document.getElementById("vue-accueil");if(!acc||typeof tuile!=="function"||typeof profil==="undefined")return;
  /* lot 3 (n° 9) : dernière liste connue dessinée tout de suite (pas de rangée qui apparaît après coup et pousse la page), puis rafraîchie */
  const cle="vl-maliste:"+profil;
  if(!document.getElementById("s-maliste")){try{const c=JSON.parse(localStorage.getItem(cle)||"null");if(c&&c.length)dessinerListe(acc,c)}catch(e){}}
  try{if(typeof LISTE!=="undefined"&&LISTE&&LISTE.maj!==undefined)dessinerListe(acc,LISTE.items||[])}catch(e){}   /* déjà lue avant ce script */
}
/* lot 4 : pas de second appel : la liste lue par la page (chargerListe → rendreListe) sert aussi au rayon */
{const rl=window.rendreListe;
 if(typeof rl==="function")window.rendreListe=function(){const r=rl.apply(this,arguments);
   try{const acc=document.getElementById("vue-accueil"),it=(typeof LISTE!=="undefined"&&LISTE&&LISTE.items)||null;
     if(acc&&it){try{localStorage.setItem("vl-maliste:"+profil,JSON.stringify(it.slice(0,20)))}catch(e){}dessinerListe(acc,it)}}catch(e){}
   return r};}
function dessinerListe(acc,it){
  let s=document.getElementById("s-maliste");
  if(!it.length){if(s)s.remove();return}
  if(!s){s=document.createElement("section");s.id="s-maliste";
    s.innerHTML=`<h2>Ma liste<span class="n" id="c-maliste"></span><button type="button" class="plus" data-vl-liste>Tout voir</button></h2><div class="rangee" id="l-maliste"></div>`;
    acc.appendChild(s)}
  const h=it.slice(0,20).map(o=>tuile(o,"liste")).join("");
  const l=s.querySelector("#l-maliste");if(l.innerHTML!==h)l.innerHTML=h;
  s.querySelector("#c-maliste").textContent=" "+it.length;
}
document.addEventListener("click",e=>{if(e.target.closest("[data-vl-liste]")&&typeof montrerVue==="function")montrerVue("ma-liste")});
maListe();


/* pwa-suite-20261224 (cohérence, constat 3) : fiche d'un film chez toi : UN bouton principal (« Lire sur la TV ») et UN lien « Versions et qualité » ;
   « Regarder en streaming » (doublon, encadré comme recommandé) passe dans « Plus d'options », sans cadre de recommandation. */
function ranger_fiche(){
  const pr=document.querySelector('#d-principal[data-k^="lire"]'),reg=document.getElementById("o-reg"),plus=document.querySelector("#d-plus-opt .d-corps");
  if(!pr||!reg||!plus)return;
  const bloc=reg.closest(".choix")||reg;if(plus.contains(bloc))return;
  reg.classList.remove("reco");const b=reg.querySelector("button.prim");if(b)b.classList.remove("prim");
  plus.prepend(bloc);
  const r=document.querySelector("#d-plus-opt .d-res");if(r&&!/streaming/.test(r.textContent))r.textContent="Streaming, "+r.textContent.charAt(0).toLowerCase()+r.textContent.slice(1);
}
let TF=0;new MutationObserver(()=>{clearTimeout(TF);TF=setTimeout(ranger_fiche,60)}).observe(document.body,{childList:true,subtree:true});
})();
