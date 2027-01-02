/* design-20261222 (phase 2) : couche de design « salle de cinéma » de la page « Mes demandes ».
   Direction : plan/design-20261222/DIRECTION.md. Chaque lot ajoute une section ; comportement, routes, identifiants et attributs data-* inchangés.
   Le style est injecté en DERNIER dans <head> (les modules options/mobile/tv/notes/vus… injectent les leurs au chargement : celui-ci passe après).
   Retour arrière : retirer la balise <script src="/design.js…"> de page.html (le reste de la page fonctionne sans ce fichier). */
(()=>{
"use strict";
const CSS=[];

/* ======================================================================================================================
   Lot D1 : jetons et composants communs
   Surfaces s0 #000 / s1 #0E0E10 / s2 #1A1A1D / s3 #26262A ; texte t1 #F2EEE6 / t2 #B3ADA2 / t3 #96918A ; laiton #D4A54A (texte #15100A).
   Tailles 12/14/16/20/28/40 ; graisses 400/600 ; rayons 6/12/20/pilule ; bouton 48 px, cible 44 px ; une ombre ; 160/240 ms.
   ==================================================================================================================== */
CSS.push(`
:root,:root:root{--s0:#000;--s1:#0E0E10;--s2:#1A1A1D;--s3:#26262A;--t1:#F2EEE6;--t2:#B3ADA2;--t3:#96918A;--laiton:#D4A54A;--sur-laiton:#15100A;
  --bg:#000;--bg2:#000;--card:#0E0E10;--card2:#1A1A1D;--txt:#F2EEE6;--dim:#B3ADA2;--line:#26262A;
  --ok:#6FCF97;--warn:#E8C06A;--bad:#FF8A80;--accent:#D4A54A;--accent-txt:#15100A;--info:#D4A54A;
  --r:12px;--r-s:6px;--r-l:20px;--ombre:0 16px 40px rgba(0,0,0,.7);--t:.16s;--t-l:.24s;--nav-h:64px}
body{font-size:16px;line-height:1.45;font-weight:400;letter-spacing:0;color:var(--t1);background:var(--s0)}
::selection{background:#D4A54A55}
/* intertitres : casse normale, sans filet doré */
section>h2{font-size:20px;font-weight:600;letter-spacing:0;line-height:1.25;color:var(--t1);gap:8px}
section>h2::before{display:none!important;content:none!important}
section>h2 .n{font-size:14px;font-weight:400;color:var(--t3)}
.sous{font-size:14px;font-weight:400;line-height:1.4;color:var(--t2)}
.bloc h4,.opt h4,#nt-bloc h4{font-size:16px;font-weight:600;letter-spacing:0;text-transform:none;color:var(--t1)}
.opt h4 small,.bloc h4 small{font-size:12px;font-weight:400;color:var(--t2);letter-spacing:0}
.detail,.n{color:var(--t2)}
/* boutons : 48 px, sans cadre, rayon 12 ; une seule action laiton par écran (button.prim) */
button,.btn,a.bt{border-radius:var(--r);font-weight:600;font-size:16px;letter-spacing:0}
button{min-height:48px;border:0!important;background:var(--s2);color:var(--t1);transition:background var(--t),color var(--t),transform .08s}
button:hover:not(:disabled){background:var(--s3)}
button:active:not(:disabled){transform:scale(.98)}
button:disabled{opacity:.55}
button.prim,a.bt.prim{background:var(--laiton-fond)!important;color:var(--sur-laiton)!important;font-weight:600}
button.prim:hover:not(:disabled){background:var(--laiton-fond-survol)!important}
button.ba{background:var(--t1);color:var(--sur-laiton)}
button.ba:hover:not(:disabled){background:#fff}
button.danger{background:var(--s2);color:var(--bad)}
button.ok{background:var(--s2);color:var(--ok)}
button.icone,.btn-icone{min-width:48px;padding:0 12px}
.fermer{min-height:44px;min-width:44px;background:rgba(0,0,0,.6)!important;border:0!important;border-radius:999px}
/* surfaces : on sépare par la surface et l'espace, plus par des cadres */
.carte,.evt,.kpi,.ligne-b,.bloc,.opt,.vide{border:0!important;border-radius:var(--r)}
.carte,.evt,.kpi,.ligne-b{background:var(--s1)}
.bloc,.opt{background:var(--s1)}
.bloc .opt,.opt .opt{background:var(--s2)}
.tuile{background:transparent!important;border:0!important;border-radius:var(--r-s)}
.tuile .vis{border-radius:var(--r-s);overflow:hidden;background:var(--s1)}
.tuile .vis img{border-radius:var(--r-s)}
@media(hover:hover){.tuile:hover{transform:none}.tuile:hover .vis{outline:2px solid #D4A54A88;outline-offset:0}}
.tuile .t{font-size:14px;font-weight:600;line-height:1.3;color:var(--t1)}
.tuile .m,.meta{font-size:12px;font-weight:400;color:var(--t2)}
.tuile .m .ic{color:var(--t2)}
/* repères : petits, neutres ; A / H en gris (l'orange de la TV n'est plus un code couleur sur la page) */
.bd{font-size:12px;font-weight:600;letter-spacing:0;padding:2px 6px;border-radius:var(--r-s);border:0!important;line-height:1.35}
.bd.tech,.bd.fel{background:rgba(0,0,0,.72);color:var(--t1)}
.bd.bib,.bd.suivi,.bd.lang,.bd.verif{background:var(--s3);color:var(--t1)}
.bd.dispo{background:var(--bd-ok-fond);color:var(--bd-ok-txt)}
.bd.encours{background:var(--bd-laiton-fond);color:var(--bd-laiton-txt)}
.bd.bientot,.bd.cinema{background:rgba(0,0,0,.72);color:var(--t1)}
.pv,.pv.A,.pv.H,.pv.AH,.prov,.prov.A,.prov.H{background:var(--s3)!important;color:var(--t1)!important;border:0!important;border-radius:var(--r-s)!important;font-weight:600}
.legende-pv{color:var(--t2);font-size:12px}
/* champs */
input[type=search],input[type=text],input:not([type]),select,textarea{border:0!important;background:var(--s2)!important;color:var(--t1);border-radius:var(--r)!important;min-height:48px;font-size:16px}
input:focus,select:focus,textarea:focus{outline:none;box-shadow:0 0 0 2px var(--laiton)!important}
input::placeholder,textarea::placeholder{color:var(--t3);opacity:1}
/* pastilles de filtre : pilule, 44 px */
.puce{min-height:44px;border-radius:999px;border:0!important;background:var(--s2);color:var(--t1);font-size:14px;font-weight:600;padding:0 16px}
.puce[aria-pressed="true"]{background:var(--t1);color:var(--sur-t1)}
html body .puce[aria-pressed="true"] .n{color:inherit}
.filtres select{min-height:44px;border-radius:999px!important;font-size:14px;padding:0 14px}
/* fenêtres : panneau s1, rayon 20, une seule ombre */
dialog{background:var(--s1);border:0!important;border-radius:var(--r-l);box-shadow:var(--ombre)}
dialog::backdrop{background:var(--voile);backdrop-filter:none}
/* message bref (toast) */
#msg,.vu-toast{background:var(--s3)!important;color:var(--t1);border:0!important;border-radius:var(--r)!important;box-shadow:var(--ombre);font-size:14px}
#msg.ok{box-shadow:inset 3px 0 0 var(--ok),var(--ombre)}#msg.err{box-shadow:inset 3px 0 0 var(--bad),var(--ombre)}
/* état vide : centré, sans pointillés */
.vide{background:transparent;color:var(--t2);text-align:center;padding:24px 16px;font-size:14px}
.squelette,.sq-ligne{border:0!important;background:linear-gradient(90deg,#0E0E10 0,#1A1A1D 50%,#0E0E10 100%);background-size:200% 100%}
/* barres de progression */
.barre{background:var(--s3);border-radius:999px;overflow:hidden}
.barre>i{background:var(--laiton-fond)}
/* focus clavier seulement */
:focus-visible,button:focus-visible,a:focus-visible,select:focus-visible,input:focus-visible,summary:focus-visible{outline:2px solid var(--laiton);outline-offset:2px}
/* aide au toucher : (i) qui ouvre une bulle (remplace les paragraphes permanents) */
.d-aide{display:inline-grid;place-items:center;position:relative;width:44px;height:44px;min-height:44px;min-width:44px;padding:0;margin:-12px -10px -12px -6px;
  background:none!important;color:var(--t3);border-radius:999px;vertical-align:middle;flex:none}
.d-aide:hover:not(:disabled){color:var(--t1);background:none!important}
.d-aide svg{width:18px;height:18px}
.d-aide[aria-expanded="true"]{color:var(--t1)}
.d-bulle{display:block;max-width:560px;margin:4px 0 8px;padding:12px 14px;border-radius:var(--r);background:var(--s2);color:var(--t2);font-size:14px;font-weight:400;line-height:1.45;letter-spacing:0}
.d-bulle[hidden]{display:none}
/* repli (« details ») : résumé à droite, chevron */
main>.vue>section:first-child,main>.vue>section:first-child>h2:first-child{margin-top:0}   /* lot A 26/12 (constat 14) : pas de marge haute en plus sous l'en-tête */
details.d-repli{background:var(--s1);border-radius:var(--r);margin:8px 0}
details.d-repli>summary{list-style:none;display:flex;align-items:center;gap:12px;min-height:56px;padding:8px 16px;cursor:pointer;font-weight:600;color:var(--t1)}
details.d-repli>summary::-webkit-details-marker{display:none}
details.d-repli>summary>:first-child:not(.d-res){flex:none;white-space:nowrap}   /* pwa-suite-20261224 : « Sorties » ne se coupe plus en « Sortie s » */
details.d-repli>summary .d-res{margin-left:auto;font-weight:400;font-size:14px;color:var(--t2);text-align:right;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
details.d-repli>summary::after{content:"";flex:none;width:8px;height:8px;border-right:2px solid var(--t3);border-bottom:2px solid var(--t3);transform:rotate(45deg);margin:-4px 4px 0 0;transition:transform var(--t)}
details.d-repli[open]>summary::after{transform:rotate(-135deg);margin-top:4px}
details.d-repli>.d-corps{padding:0 16px 16px}
details.d-repli .bloc,details.d-repli .opt{background:transparent;padding-left:0;padding-right:0;margin:0}
@media (prefers-reduced-motion: reduce){*,*::before,*::after{animation-duration:0s!important;transition-duration:0s!important}}
`);

/* ---------- composants partagés ---------- */
const $=(s,r)=>(r||document).querySelector(s),$$=(s,r)=>[...(r||document).querySelectorAll(s)];
const ico=n=>`<svg class="ic" aria-hidden="true"><use href="#i-${n}"/></svg>`;
let NA=0;
/* (i) : bouton qui montre / cache une bulle de texte placée juste après le bloc donné */
function aide(apres,html,libelle){
  if(!apres||apres.dataset.dAide)return null;
  apres.dataset.dAide="1";
  const id="d-bulle-"+(++NA),b=document.createElement("button");
  b.type="button";b.className="d-aide";b.setAttribute("aria-expanded","false");b.setAttribute("aria-controls",id);
  b.setAttribute("aria-label",libelle||"Explication");b.innerHTML=ico("info");
  const p=document.createElement("p");p.className="d-bulle";p.id=id;p.hidden=true;p.innerHTML=html;
  b.addEventListener("click",e=>{e.stopPropagation();p.hidden=!p.hidden;b.setAttribute("aria-expanded",String(!p.hidden))});
  return {bouton:b,bulle:p};
}
window.designAide=aide;


/* ======================================================================================================================
   Lot D2 : navigation, en-tête, recherche, accueil
   - retour du téléphone : ferme la feuille ou la fiche ouverte au lieu de quitter la page (historique du navigateur) ;
   - feuilles du bas : poignée, glisser vers le bas ou toucher à l'extérieur pour fermer ;
   - en-tête : titre de l'écran (grand, réduit au défilement), loupe, profil (feuille) ; Médiathèque, Séance, Aide rangées dans « Plus » ;
   - barre du bas (téléphone) : Accueil, Ma liste, Calendrier, TV, Plus (5 entrées, libellées) ; Collections, Mes notes, Gardés, Bilan dans « Plus » ;
   - recherche derrière la loupe : clavier ouvert directement, raccourcis vers les fonctions (« notes », « télécharger »…), assistant dessous ;
   - accueil : « À la une » (vrai visuel large, net, dégradé en bas seulement), En cours en lignes (détail en feuille), affiches sans boutons,
     sous-titres de rangée derrière (i), marge basse : la barre du bas ne recouvre plus la dernière rangée.
   ==================================================================================================================== */
CSS.push(`
body{padding-bottom:calc(var(--nav-h) + env(safe-area-inset-bottom) + 32px)!important}
html{scroll-padding-bottom:calc(var(--nav-h) + env(safe-area-inset-bottom) + 24px)}
/* en-tête : titre de l'écran, loupe, profil */
header{background:color-mix(in srgb,var(--s0) 94%,transparent)!important;border-bottom:0!important;padding-bottom:8px}
body.d-replie header{box-shadow:0 1px 0 var(--s3)}
.haut{gap:8px;min-height:52px}
.haut>.profils,.haut>#ombi,.haut>#seance,.haut>#b-aide{display:none!important}
h1{font-size:28px!important;font-weight:600!important;letter-spacing:0!important;line-height:1.2;transition:font-size var(--t)}
h1 .mes,h1 .mc,h1 small{display:none!important}
h1 .d-ecran{display:inline}
body.d-replie h1{font-size:20px!important}
#d-actions{display:flex;gap:4px;flex:none;align-items:center}
#d-actions button{min-height:44px;min-width:44px;width:44px;padding:0;border-radius:999px;background:transparent;color:var(--t1);display:grid;place-items:center}
#d-actions button:hover:not(:disabled){background:var(--s2)}
#d-actions svg{width:24px;height:24px}
#d-avatar .d-ini{width:32px;height:32px;border-radius:999px;background:var(--s3);color:var(--t1);display:grid;place-items:center;font-size:14px;font-weight:600}
body.enfants #d-avatar .d-ini{background:#2B4A7A}
/* recherche : cachée derrière la loupe */
.recherche{display:none;align-items:center;gap:8px}
body.d-cherche .recherche{display:flex}
.recherche>.d-champ{position:relative;flex:1;min-width:0}
.recherche input{padding-left:40px!important;padding-right:44px!important}
#d-annuler{flex:none;min-height:44px;background:transparent;color:var(--t1);padding:0 4px;font-weight:400}
#d-annuler:hover:not(:disabled){background:transparent;color:var(--laiton)}
body.d-cherche .vue,body.d-cherche #s-reprendre{display:none!important}
#d-panneau{display:none;margin:8px 0 0}
body.d-cherche #d-panneau{display:block}
body.cherche #d-panneau .d-raccourcis.d-vide{display:none}
#d-panneau #as-barre{display:block!important;margin:0 0 16px}
#d-panneau #as-barre .sous{display:block!important}
.d-groupe-t{font-size:14px;font-weight:600;color:var(--t2);margin:16px 4px 8px}
/* listes groupées (façon réglages) : icône, libellé, valeur à droite, chevron */
.d-liste{background:var(--s1);border-radius:var(--r);overflow:hidden;margin:0 0 16px;padding:0;list-style:none}
.d-liste>li+li>.d-ligne,.d-liste>.d-ligne+.d-ligne{box-shadow:inset 0 1px 0 var(--s3)}
.d-ligne,#menu-plus a,#menu-plus .lien,#menu-plus #b-aide{display:flex!important;align-items:center;gap:12px;width:100%;min-height:52px;padding:8px 16px!important;margin:0;
  background:transparent!important;border:0!important;border-radius:0!important;color:var(--t1)!important;text-decoration:none;font-size:16px;font-weight:400!important;text-align:left;box-sizing:border-box}
.d-ligne:hover:not(:disabled),#menu-plus a:hover{background:var(--s2)!important}
.d-ligne>svg,#menu-plus a>svg,#menu-plus #b-aide>svg{width:22px;height:22px;color:var(--t2);flex:none}
.d-ligne .d-lib,#menu-plus a>span{flex:1;min-width:0}
.d-ligne .d-lib small,#menu-plus a small{display:block;color:var(--t2);font-size:12px;font-weight:400;margin-top:2px}
.d-ligne .d-val{color:var(--t2);font-size:14px;margin-left:auto;text-align:right}
.d-ligne.d-chev::after,#menu-plus a::after,#menu-plus #b-aide::after{content:"";flex:none;width:8px;height:8px;border-right:2px solid var(--t3);border-top:2px solid var(--t3);transform:rotate(45deg);margin-left:4px}
.d-ligne.d-destr{color:var(--bad)!important}.d-ligne.d-destr>svg{color:var(--bad)}
.d-ligne[aria-checked="true"] .d-val{color:var(--laiton)}
/* feuilles du bas (téléphone) ; fenêtre centrée (PC) */
dialog.d-feuille,dialog.vu-feuille{padding:0;width:100%;max-width:560px;max-height:88vh;color:var(--t1)}
@media(max-width:899px){
  dialog.d-feuille,dialog.vu-feuille{margin:auto 0 0 0;max-width:none;border-radius:var(--r-l) var(--r-l) 0 0;padding-bottom:env(safe-area-inset-bottom)}
  dialog.d-feuille[open],dialog.vu-feuille[open]{animation:d-monte var(--t-l) ease-out}
}
@keyframes d-monte{from{transform:translateY(40px);opacity:.4}to{transform:none;opacity:1}}
.d-poignee{display:block;width:100%;height:44px;min-height:44px;margin-bottom:0;padding:0;background:transparent!important;border-radius:0;position:relative;cursor:grab;touch-action:none}
.d-feuille-t h3[tabindex="-1"]:focus{outline:none!important;box-shadow:none!important}
.d-poignee::before{content:"";position:absolute;left:50%;top:8px;width:40px;height:5px;margin-left:-20px;border-radius:3px;background:var(--t3);opacity:.7}
.d-feuille-t{display:flex;align-items:center;gap:8px;padding:0 8px 8px 16px}
.d-feuille-t h3{flex:1;margin:0;font-size:20px;font-weight:600}
.d-feuille-t .fermer{position:static!important}
.d-feuille-c{padding:0 16px 16px;overflow:auto;max-height:calc(88vh - 80px)}
/* barre du bas : 5 entrées libellées (téléphone) */
@media(max-width:899px){
  nav.vues{height:auto;min-height:var(--nav-h);background:color-mix(in srgb,var(--s0) 96%,transparent)!important;border-top:0!important;box-shadow:0 -1px 0 var(--s3)}
  nav.vues a[data-v="collections"]{display:none!important}
  /* audits-20261227 : plus de « order » ici : l'ordre affiché est celui du document (navigation.js range les liens), pour Tab et le lecteur d'écran.
     Nettoyage sans effet visible : navigation.js imposait déjà order:0!important aux entrées de #nav5, ces règles ne servaient plus (reprise après contre-vérification) */
  nav.vues a,nav.vues .onglet-plus,nav.vues #tv-pastille{flex:1 1 0!important;min-width:0!important;font-size:12px!important;font-weight:400!important;color:var(--t2)}
  nav.vues a[aria-current="page"],nav.vues .onglet-plus.actif,nav.vues .onglet-plus[aria-expanded="true"]{color:var(--laiton)!important;font-weight:600!important}
  nav.vues a[aria-current="page"]::before,.onglet-plus.actif::before{display:none!important}
  nav.vues #tv-pastille{all:unset;flex:1 1 0;display:flex!important;flex-direction:column;align-items:center;justify-content:center;gap:2px;min-height:52px;
    font-size:12px;color:var(--t2);position:relative;cursor:pointer;-webkit-tap-highlight-color:transparent}
  nav.vues #tv-pastille .tv-txt{display:inline!important;font-size:12px}
  nav.vues #tv-pastille .ic{width:24px!important;height:24px!important}
  nav.vues #tv-pastille .pt{position:absolute;top:6px;left:calc(50% + 8px);width:8px;height:8px}
  nav.vues #tv-pastille:focus-visible{outline:2px solid var(--laiton)}
}
#tv-pastille.lit .pt{background:var(--ok)!important}
/* « Plus » : feuille groupée (téléphone) ou menu sous l'en-tête (PC) */
#menu-plus{position:fixed!important;left:0!important;right:0!important;bottom:0!important;top:auto!important;min-width:0!important;max-height:85vh;overflow:auto;
  background:var(--s1)!important;border:0!important;border-radius:var(--r-l) var(--r-l) 0 0!important;box-shadow:var(--ombre)!important;
  padding:0 16px calc(16px + env(safe-area-inset-bottom))!important;z-index:70!important;animation:d-monte var(--t-l) ease-out}
#menu-plus .d-liste{background:var(--s2)}
#d-voile{position:fixed;inset:0;background:rgba(0,0,0,.6);z-index:65}
#d-voile[hidden]{display:none}
@media(min-width:900px){
  html body #menu-plus:not([hidden]){display:block!important;left:auto!important;right:max(16px,calc(50vw - 590px))!important;top:64px!important;bottom:auto!important;width:360px;border-radius:var(--r-l)!important}
  nav.vues .onglet-plus{display:flex!important;align-items:center;gap:6px;min-height:44px;padding:0 14px;border-radius:999px;background:transparent;color:var(--t1);font-size:14px}
  nav.vues a[data-v="chercher"]{display:none!important}
}
/* PC : une seule ligne d'en-tête (titre, onglets, actions) */
@media(min-width:900px){
  header{display:grid;grid-template-columns:auto 1fr auto;align-items:center;column-gap:16px;padding-top:12px}
  header .haut{display:contents}
  header h1{grid-column:1;grid-row:1;font-size:20px!important}
  header nav.vues{grid-column:2;grid-row:1;margin:0!important;padding:0!important;max-width:none!important;background:transparent!important;border:0!important;box-shadow:none;justify-content:flex-start}
  header #d-actions{grid-column:3;grid-row:1}
  header .recherche{grid-column:1/-1;grid-row:2;margin-top:8px}
  nav.vues a{border:0!important;background:transparent!important;font-size:14px!important;min-height:44px!important;padding:0 12px!important;border-radius:999px!important;color:var(--t2)}
  nav.vues a .ic{display:none}
  nav.vues a[aria-current="page"]{color:var(--t1)!important;background:var(--s2)!important}
  nav.vues #tv-pastille{min-height:44px!important;background:transparent!important;border:0!important;color:var(--t1)!important;box-shadow:none!important}
}
/* accueil : À la une */
#d-une{position:relative;margin:0 -16px 8px;min-height:0}
#d-une .d-une-img img{animation:uneIn .6s ease}@keyframes uneIn{from{opacity:.25}to{opacity:1}}
#d-une .d-une-annonce{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);margin:0}
#d-une .d-une-fl{display:none;position:absolute;top:50%;transform:translateY(-50%);z-index:2;width:48px;height:48px;min-width:48px;padding:0;border-radius:50%;
  border:0;background:rgba(0,0,0,.45);color:#F2EEE6;align-items:center;justify-content:center;opacity:0;transition:opacity .2s}
#d-une .d-une-fl svg{width:24px;height:24px}#d-une .d-une-g{left:12px}#d-une .d-une-g svg{transform:scaleX(-1)}#d-une .d-une-d{right:12px}
@media(min-width:900px){#d-une .d-une-fl{display:inline-flex}#d-une:hover .d-une-fl,#d-une .d-une-fl:focus-visible{opacity:1}}
@media(prefers-reduced-motion:reduce){#d-une .d-une-img img{animation:none}}
#d-une[hidden]{display:none}
#d-une .d-une-img{position:relative;aspect-ratio:16/10;max-height:62vh;width:100%;overflow:hidden;background:var(--s1)}
#d-une img{width:100%;height:100%;object-fit:cover;display:block}
#d-une .d-une-img::after{content:"";position:absolute;left:0;right:0;bottom:0;height:55%;background:linear-gradient(to bottom,transparent,var(--s0))}
#d-une .d-une-txt{position:relative;margin-top:-88px;padding:0 16px;z-index:1}
#d-une .d-une-sur{font-size:12px;font-weight:600;color:var(--laiton);letter-spacing:.04em;text-transform:uppercase}
#d-une h2{margin:4px 0 4px;font-size:28px;font-weight:600;line-height:1.15;text-shadow:0 2px 12px #000}
#d-une .d-une-m{font-size:14px;color:var(--t2);margin:0 0 12px}
#d-une .d-une-bt{display:flex;gap:8px;flex-wrap:wrap}
#d-une .d-une-bt button{flex:1 1 140px;max-width:240px;display:inline-flex;align-items:center;justify-content:center;gap:8px}
@media(min-width:900px){#d-une{margin:0 0 16px;border-radius:var(--r-l);overflow:hidden}#d-une .d-une-img{aspect-ratio:21/8}
  #d-une .d-une-txt{position:absolute;left:32px;bottom:32px;margin:0;max-width:520px}#d-une h2{font-size:40px}
  #d-une .d-une-img::after{height:70%;background:linear-gradient(to bottom,transparent,color-mix(in srgb,var(--s0) 92%,transparent))}}
/* rangées d'affiches : plus petites, sans boutons ni cadre ; au plus deux repères */
.rangee{grid-auto-columns:30vw!important;gap:8px!important}
@media(min-width:700px){.rangee{grid-auto-columns:150px!important;gap:12px!important}}
#l-recents.rangee{grid-auto-columns:30vw!important}
@media(min-width:700px){#l-recents.rangee{grid-auto-columns:150px!important}}
.rangee .tuile .act,.grille .tuile .act{display:none!important}
.tuile .txt{padding:6px 2px 0!important}
.tuile .t{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;line-clamp:2;overflow:hidden;overflow-wrap:break-word;white-space:normal;font-size:14px!important}
.tuile .t .m{display:none}
.rangee .tuile .m{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.tuile .r{font-size:12px;color:var(--t2);display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.tuile .haut-g .bd.bib,.tuile .haut-g .bd.dispo,.tuile .haut-g .bd.suivi+.bd.suivi{display:none}
.tuile .haut-g .bd:nth-child(n+3){display:none}
.tuile .bas-g .pv,.tuile .bas-g .prov,.tuile .vis .pv{display:none!important}
.tuile .bas-g .bd:nth-child(n+3){display:none}
#vue-accueil .legende-pv,#s-recherche .legende-pv{display:none!important}
section>h2 .plus{min-height:44px;background:transparent!important;color:var(--t2)!important;font-size:14px!important;font-weight:400!important;padding:0 4px!important}
section>h2 .plus:hover:not(:disabled){color:var(--t1)!important}
section{margin:24px 0 8px}
/* En cours : lignes compactes ; détail en feuille */
#l-encours{display:flex;flex-direction:column;gap:0;background:var(--s1);border-radius:var(--r);overflow:hidden}
.carte.d-dem{display:grid!important;grid-template-columns:48px 1fr auto;gap:12px;align-items:center;padding:8px 12px 8px 8px!important;background:transparent!important;border-radius:0!important;margin:0!important;min-height:72px;cursor:pointer}
.carte.d-dem+.carte.d-dem{box-shadow:inset 0 1px 0 var(--s3)}
.carte.d-dem .d-aff{width:48px;height:72px;min-height:0;padding:0;border-radius:var(--r-s);overflow:hidden;background:var(--s2)}
.carte.d-dem .d-aff img{width:100%;height:100%;object-fit:cover;display:block}
.carte.d-dem .d-corps{min-width:0}
.carte.d-dem .d-t{font-size:16px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin:0}
.carte.d-dem .d-e{font-size:14px;color:var(--t2);margin-top:2px;display:flex;flex-wrap:wrap;gap:4px 8px;align-items:center}
.carte.d-dem .d-e .d-pt{width:8px;height:8px;border-radius:50%;background:var(--t3);flex:none}
.carte.d-dem.c-telechargement .d-pt,.carte.d-dem.c-import .d-pt,.carte.d-dem.c-recherche .d-pt{background:var(--laiton-fond)}
.carte.d-dem.c-disponible .d-pt,.carte.d-dem.c-partiel .d-pt{background:var(--ok)}
.carte.d-dem.c-echec .d-pt,.carte.d-dem.c-bloque .d-pt{background:var(--bad)}
.carte.d-dem.c-bloque.tf-att .d-pt{background:var(--laiton-fond)}   /* Trident : fusion possible = décision attendue, pas une erreur */
.carte.d-dem.c-attente .d-pt{background:var(--warn)}
.carte.d-dem .barre{height:4px;margin-top:6px}
.carte.d-dem .d-ouvrir{min-height:44px;min-width:44px;width:44px;padding:0;background:transparent;color:var(--t3);display:grid;place-items:center}
.d-badge-repli{display:inline-block;font-size:12px;font-weight:600;color:var(--bd-laiton-txt);background:var(--bd-laiton-fond);border-radius:var(--r-s);padding:2px 6px}
.d-dem-feuille .etapes{display:flex;gap:4px;margin:4px 0 12px}
.d-dem-feuille .etape{flex:1;font-size:12px;color:var(--t2);padding-top:8px;border:0!important;box-shadow:inset 0 3px 0 var(--s3)}
.d-dem-feuille .etape.fait{box-shadow:inset 0 3px 0 var(--ok)}
.d-dem-feuille .etape.en{box-shadow:inset 0 3px 0 var(--laiton);color:var(--t1)}
.d-dem-feuille .etape.en.mauvais{box-shadow:inset 0 3px 0 var(--bad)}
.d-dem-feuille .d-etat{font-size:16px;font-weight:600;margin:0 0 4px}
.d-dem-feuille .actions{display:flex;flex-direction:column;gap:8px;margin-top:16px}
.d-dem-feuille .actions button{width:100%}
.d-dem-feuille .d-tf{margin-top:16px}.d-dem-feuille .d-tf-e{margin:0;font-size:14px;line-height:1.5;color:var(--t1)}.d-dem-feuille .d-tf .actions{margin-top:8px}.d-dem-feuille .d-tf-err{color:var(--bad)}   /* trident-bouton-20261229 ; rouge pour l'échec seulement */
`);

CSS.push(`
/* correctifs D2 (contrôle WebKit 390) */
html body nav.vues #tv-pastille{background:transparent!important;border:0!important;box-shadow:none!important;border-radius:var(--r)!important;opacity:1!important}
@media(max-width:899px){html body nav.vues #tv-pastille{width:auto!important;min-width:0!important;height:auto!important;padding:0!important;margin:0!important;color:var(--t2)!important}}
body.d-cherche #d-loupe{display:none}
.d-poignee::after{content:"";position:absolute;left:0;right:0;top:0;bottom:0}
dialog:focus,dialog:focus-visible{outline:none!important}
#d-profils .profils{display:block!important;background:none!important;border:0!important;padding:0!important;border-radius:0!important}
#d-profils .profils button{background:transparent!important;color:var(--t1)!important;border-radius:0!important;width:100%;padding:8px 16px!important;min-height:64px!important}
#d-profils .profils button+button{box-shadow:inset 0 1px 0 var(--s3)}
#d-profils .profils button::after{display:none}
#d-profils .profils button .d-val svg{color:var(--laiton);width:22px;height:22px}
#menu-plus .lien::after,#menu-plus #b-aide::after{position:static!important;inset:auto!important}
#menu-plus #b-aide>span{flex:1;min-width:0;text-align:left}
#menu-plus #b-aide small{display:block;color:var(--t2);font-size:12px;font-weight:400;margin-top:2px}
#menu-plus .d-liste{margin:0 0 12px}
/* « À la une » sur téléphone : l'affiche (nette, en couleur) en grand ; l'image large reste pour le PC */
#d-une .d-une-bt button{white-space:nowrap}
#d-une .d-une-aff{display:block;width:120px;border-radius:var(--r-s);margin:0 0 16px;box-shadow:var(--ombre)}
@media(max-width:899px){
  #d-une{margin:4px 0 8px}
  #d-une .d-une-img{aspect-ratio:4/5;max-height:none;border-radius:var(--r);background:var(--s1)}
  #d-une .d-une-img img{object-position:50% 20%}
  #d-une .d-une-img::after{height:50%;background:linear-gradient(to bottom,transparent,color-mix(in srgb,var(--s0) 92%,transparent))}
  #d-une .d-une-txt{position:absolute;left:0;right:0;bottom:16px;margin:0;padding:0 16px}
}
`);

/* ---------- historique : retour du téléphone = fermer la couche du dessus ---------- */
/* pwa-qualite-20261223 : plusieurs couches fermées d'un coup (Échap ×2, menu puis fiche) : UN seul retour de n entrées (history.go(-n)) ;
   deux history.back() lancés de suite n'en font qu'un dans Safari (vérifié WebKit) : une entrée restait, il fallait appuyer deux fois sur « retour » */
const PILE=[];let RETOURS=0,A_POUSSER=0,A_RECULER=0,T_VOL=0;
function pousserEnAttente(){while(A_POUSSER>0){A_POUSSER--;history.pushState({dCouche:PILE.length},"",location.href)}}
function reculer(){
  if(RETOURS||!A_RECULER)return;
  const n=A_RECULER;A_RECULER=0;RETOURS=1;history.go(-n);
  clearTimeout(T_VOL);T_VOL=setTimeout(()=>{if(RETOURS){RETOURS=0;reculer();if(!RETOURS)pousserEnAttente()}},1500);   /* filet : retour sans effet */
}
function pousser(couche){
  couche.url=location.href;PILE.push(couche);
  setTimeout(()=>{if(!PILE.includes(couche)||couche.poussee)return;couche.poussee=true;
    if(RETOURS||A_RECULER){A_POUSSER++;return}history.pushState({dCouche:PILE.length},"",location.href);couche.url=location.href},0);
}
function retirer(couche){
  const i=PILE.indexOf(couche);if(i<0)return;PILE.splice(i,1);
  if(couche.parRetour||!couche.poussee)return;
  if(location.href!==couche.url)return;   /* la couche a mené ailleurs (Plus › Gardés…) : pas de retour, sinon on revient à l'ancienne vue */
  if(A_POUSSER>0){A_POUSSER--;return}     /* son entrée n'était pas encore posée */
  /* fermée puis partie ailleurs dans le même geste (recherche › « Aller à », onglet) : pas de retour non plus, il ramènerait à l'écran de départ */
  A_RECULER++;setTimeout(()=>{if(A_RECULER&&location.href!==couche.url){A_RECULER--;if(!A_RECULER&&!RETOURS)pousserEnAttente();return}reculer()},0);
}
window.addEventListener("popstate",()=>{
  if(RETOURS){RETOURS=0;clearTimeout(T_VOL);if(A_RECULER)reculer();if(!RETOURS)pousserEnAttente();return}
  const c=PILE[PILE.length-1];if(!c||!c.poussee)return;
  if(location.href!==c.url)return;           // navigation d'ancre (#calendrier…) : pas un retour sur la couche
  c.parRetour=true;PILE.pop();c.fermer();
});
{const orig=HTMLDialogElement.prototype.showModal;
 HTMLDialogElement.prototype.showModal=function(){
   orig.apply(this,arguments);
   if(this._dCouche&&PILE.includes(this._dCouche))return;
   const dl=this,c={fermer:()=>{if(dl.open)dl.close()}};dl._dCouche=c;pousser(c);
   dl.addEventListener("close",function f(){dl.removeEventListener("close",f);if(dl._dCouche===c){dl._dCouche=null;retirer(c)}});
 };}
window.designCouche={pousser,retirer};

/* ---------- feuille du bas générique (poignée, glisser pour fermer, toucher à l'extérieur) ---------- */
function glisser(dl,poignee){
  /* pwa-suite-20261224 (lot 3) : la feuille suit le doigt (poignée, en-tête, ou contenu déjà en haut), avec la vitesse du geste :
     lâchée au-delà d'un tiers de sa hauteur ou lancée vers le bas (> 0,5 px/ms), elle se ferme ; sinon elle revient en place. */
  if(!poignee||dl._dGlisse)return;dl._dGlisse=1;
  let y0=null,x0=0,dy=0,v=0,yP=0,tP=0,actif=false,depuisContenu=false;
  const H=()=>dl.getBoundingClientRect().height||400;
  const scroller=t=>{for(let n=t;n&&n!==dl;n=n.parentElement){if(n.scrollHeight>n.clientHeight+2&&/(auto|scroll)/.test(getComputedStyle(n).overflowY))return n}return null};
  const debut=(x,y,t,cible)=>{if(cible.closest("input,textarea,select,[contenteditable]"))return;
    const tete=cible===poignee||cible.closest(".d-poignee,.d-feuille-t,.vu-t");const sc=tete?null:scroller(cible);
    if(!tete&&sc&&sc.scrollTop>0)return;if(!tete&&!sc&&!cible.closest(".d-feuille-c,.vu-c"))return;
    depuisContenu=!tete;y0=y;x0=x;dy=0;v=0;yP=y;tP=t;actif=false};
  const bouge=(x,y,t,ev)=>{if(y0==null)return false;const d=y-y0;
    if(!actif){if(Math.abs(d)<8&&Math.abs(x-x0)<8)return false;if(d<=0||Math.abs(x-x0)>Math.abs(d)){y0=null;return false}actif=true;dl.style.transition="none"}
    dy=Math.max(0,d);const dt=t-tP;if(dt>0)v=.7*((y-yP)/dt)+.3*v;yP=y;tP=t;
    dl.style.transform=`translateY(${dy}px)`;return true};
  const fin=()=>{if(y0==null)return;y0=null;if(!actif)return;actif=false;
    const h=H();dl.style.transition=`transform var(--d-dur,240ms) var(--d-ease,ease)`;
    if(dy>h/3||v>.5){dl.style.transform=`translateY(${h+40}px)`;setTimeout(()=>{dl.style.transition="";dl.style.transform="";dl._dSansAnim=1;dl.close();dl._dSansAnim=0},200)}
    else{dl.style.transform="";setTimeout(()=>{if(!actif)dl.style.transition=""},260)}};
  /* doigt : événements tactiles (le contenu défile normalement tant qu'il n'est pas en haut) */
  dl.addEventListener("touchstart",e=>{if(e.touches.length!==1)return;const t=e.touches[0];debut(t.clientX,t.clientY,e.timeStamp,e.target)},{passive:true});
  dl.addEventListener("touchmove",e=>{if(y0==null||e.touches.length!==1)return;const t=e.touches[0];if(bouge(t.clientX,t.clientY,e.timeStamp)&&e.cancelable)e.preventDefault()},{passive:false});
  dl.addEventListener("touchend",fin);dl.addEventListener("touchcancel",fin);
  /* souris : la poignée seulement */
  let souris=false;
  poignee.addEventListener("pointerdown",e=>{if(e.pointerType!=="mouse")return;souris=true;debut(e.clientX,e.clientY,e.timeStamp,poignee);try{poignee.setPointerCapture(e.pointerId)}catch(x){}});
  poignee.addEventListener("pointermove",e=>{if(souris)bouge(e.clientX,e.clientY,e.timeStamp)});
  const finS=()=>{if(souris){souris=false;fin()}};poignee.addEventListener("pointerup",finS);poignee.addEventListener("pointercancel",finS);
  poignee.addEventListener("click",()=>{if(dy<5)dl.close()});
}
/* lot 3 : fermeture animée (la feuille redescend, 200 ms) ; un nouvel affichage annule la fermeture en cours ; « réduire les animations » : immédiate */
{const fermer=HTMLDialogElement.prototype.close,ouvrir=HTMLDialogElement.prototype.showModal;
 const moins=()=>matchMedia("(prefers-reduced-motion: reduce)").matches;
 HTMLDialogElement.prototype.close=function(){
   const a=arguments,dl=this;
   if(!dl.open||dl._dSansAnim||moins()||!dl.matches(".d-feuille,.vu-feuille")||document.hidden)return fermer.apply(dl,a);
   if(dl._dSort)return;
   dl.classList.add("d-sort");dl._dSort=setTimeout(()=>{dl._dSort=0;dl.classList.remove("d-sort");if(dl.open)fermer.apply(dl,a)},200);
 };
 HTMLDialogElement.prototype.showModal=function(){
   if(this._dSort){clearTimeout(this._dSort);this._dSort=0;this.classList.remove("d-sort");if(this.open)return}
   if(this.hasAttribute("open"))return;   /* 29/12 : déjà ouverte (fermeture animée annulée juste avant par feuille()) : pas de showModal natif sur un dialog ouvert (InvalidStateError sur certains WebKit) */
   return ouvrir.apply(this,arguments);
 };
 /* pendant la fermeture animée, la feuille est déjà « fermée » pour le code (if(!x.open)x.showModal() la rouvre) */
 const po=Object.getOwnPropertyDescriptor(HTMLDialogElement.prototype,"open");
 if(po&&po.get&&po.configurable)Object.defineProperty(HTMLDialogElement.prototype,"open",{configurable:true,enumerable:po.enumerable,
   get(){return this._dSort?false:po.get.call(this)},set(v){po.set.call(this,v)}});}
function feuille(id,titre){
  let dl=document.getElementById(id);
  if(!dl){
    dl=document.createElement("dialog");dl.id=id;dl.className="d-feuille";dl.setAttribute("aria-labelledby",id+"-t");
    dl.innerHTML=`<button type="button" class="d-poignee" aria-label="Fermer"></button><div class="d-feuille-t"><h3 id="${id}-t"></h3><button type="button" class="fermer" aria-label="Fermer">${ico("x")}</button></div><div class="d-feuille-c"></div>`;
    dl.addEventListener("click",e=>{if(e.target===dl||e.target.closest(".d-feuille-t .fermer"))dl.close()});
    glisser(dl,dl.querySelector(".d-poignee"));
    document.body.appendChild(dl);
  }
  dl.querySelector("h3").textContent=titre;
  /* lot V (ECARTS D1) : à l'ouverture, le focus va sur le titre (pas sur « Fermer ») ; une feuille qui pose elle-même son focus ensuite garde le sien */
  if(!dl._dFocus){dl._dFocus=1;const h=dl.querySelector("h3");h.tabIndex=-1;h.style.outline="none";const sm=dl.showModal.bind(dl);dl.showModal=function(){sm();try{h.focus({preventScroll:true})}catch(e){}}}
  if(dl._dSort){clearTimeout(dl._dSort);dl._dSort=0;dl.classList.remove("d-sort")}   /* lot 3 : rouverte pendant sa fermeture animée : elle reste ouverte */
  return dl;
}
window.designFeuille=feuille;
/* feuilles de vus.js (menus « … ») : même poignée */
new MutationObserver(()=>{$$("dialog.vu-feuille:not([data-d])").forEach(dl=>{dl.dataset.d="1";
  const p=document.createElement("button");p.type="button";p.className="d-poignee";p.setAttribute("aria-label","Fermer");
  new MutationObserver(()=>{if(dl.firstElementChild!==p)dl.prepend(p)}).observe(dl,{childList:true});dl.prepend(p);glisser(dl,p)})}).observe(document.body,{childList:true});

/* ---------- symboles supplémentaires (Lucide, ISC) ---------- */
document.body.insertAdjacentHTML("afterbegin",`<svg xmlns="http://www.w3.org/2000/svg" width="0" height="0" style="position:absolute" aria-hidden="true" focusable="false">
<symbol id="i-user-round" viewBox="0 0 24 24"><circle cx="12" cy="8" r="5"/><path d="M20 21a8 8 0 0 0-16 0"/></symbol>
<symbol id="i-smile" viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"/><path d="M8 14s1.5 2 4 2 4-2 4-2"/><line x1="9" x2="9.01" y1="9" y2="9"/><line x1="15" x2="15.01" y1="9" y2="9"/></symbol>
<symbol id="i-sliders-horizontal" viewBox="0 0 24 24"><line x1="21" x2="14" y1="4" y2="4"/><line x1="10" x2="3" y1="4" y2="4"/><line x1="21" x2="12" y1="12" y2="12"/><line x1="8" x2="3" y1="12" y2="12"/><line x1="21" x2="16" y1="20" y2="20"/><line x1="12" x2="3" y1="20" y2="20"/><line x1="14" x2="14" y1="2" y2="6"/><line x1="8" x2="8" y1="10" y2="14"/><line x1="16" x2="16" y1="18" y2="22"/></symbol>
<symbol id="i-disc-3" viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"/><path d="M6 12c0-1.7.7-3.2 1.8-4.2"/><circle cx="12" cy="12" r="2"/><path d="M18 12c0 1.7-.7 3.2-1.8 4.2"/></symbol>
</svg>`);

/* ---------- en-tête : titre de l'écran, loupe, profil ---------- */
const haut=$("header .haut"),h1=$("header h1");
const NOMS={accueil:"Accueil",calendrier:"Sorties",mediatheque:"Médiathèque",demandes:"Demandes",notifications:"Notifications",nuit:"Cette nuit",gouts:"Tes goûts","ma-liste":"Ma liste",collections:"Collections",gardes:"Gardés",bilan:"Bilan",disques:"Mes disques"};   /* L3-navigation (27/12) : Mes disques avait le titre « Médiathèque » (« Pour toi » : plus bas, NOMS["pour-toi"]) */   /* idées d'ergonomie (29/12), I7 : l'onglet Accueil est titré « Accueil » (« Médiathèque » se confondait avec l'onglet du même nom) */
if(h1&&!h1.querySelector(".d-ecran"))h1.insertAdjacentHTML("afterbegin",`<span class="d-ecran">Médiathèque</span>`);
/* L3-navigation (27/12) : chez les Enfants, l'onglet « Bientôt » ouvre un écran titré « Bientôt » ; le texte n'est réécrit que s'il change */
function titreEcran(){const e=h1&&h1.querySelector(".d-ecran");if(!e)return;
  const B=document.body,v=B.dataset.vue||"accueil",en=B.classList.contains("enfants");
  const t=B.classList.contains("d-cherche")?"Rechercher":en&&v==="accueil"?"Enfants":en&&v==="calendrier"?"Bientôt":NOMS[v]||"Médiathèque";
  if(e.textContent!==t)e.textContent=t}
new MutationObserver(titreEcran).observe(document.body,{attributes:true,attributeFilter:["data-vue","class"]});titreEcran();
let replie=false;
addEventListener("scroll",()=>{const r=scrollY>24;if(r!==replie){replie=r;document.body.classList.toggle("d-replie",r)}},{passive:true});
const act=document.createElement("div");act.id="d-actions";
act.innerHTML=`<button type="button" id="d-loupe" aria-label="Rechercher un titre ou une fonction" title="Rechercher">${ico("search")}</button>
<button type="button" id="d-avatar" aria-haspopup="dialog" aria-label="Profil : Parent. Changer de profil" title="Profil"><span class="d-ini">J</span></button>`;
if(haut)haut.appendChild(act);
/* profil : feuille avec les deux profils (mêmes boutons qu'avant : .profils button[data-p]) */
const profils=$(".profils");
const fProfil=feuille("d-profil","Profil");
{const c=fProfil.querySelector(".d-feuille-c");
 c.innerHTML=`<div class="d-liste" id="d-profils"></div><p class="sous">Enfants : dessins animés et films familiaux en VF ; suppression et changement de qualité réservés au profil Parent. Revenir à Parent se fait d'un toucher.</p>`;
 if(profils){c.querySelector("#d-profils").appendChild(profils);
   profils.querySelectorAll("button[data-p]").forEach(b=>{b.classList.add("d-ligne");const p=b.dataset.p;
     b.innerHTML=`${ico(p==="enfants"?"smile":"user-round")}<span class="d-lib">${p==="enfants"?"Enfants":"Parent"}<small>${p==="enfants"?"Dessins animés et films familiaux":"Tout le catalogue, gestion de la médiathèque"}</small></span><span class="d-val">${ico("check")}</span>`;
     b.addEventListener("click",()=>setTimeout(()=>{if(fProfil.open)fProfil.close()},150))})}}
function majAvatar(){if(window.profilsMaj){window.profilsMaj();return}   /* pwa-suite-20261224 : profils du foyer (profils.js) */
  const e=document.body.classList.contains("enfants"),b=$("#d-avatar");if(!b)return;
  b.querySelector(".d-ini").textContent=e?"E":"J";b.setAttribute("aria-label","Profil : "+(e?"Enfants":"Parent")+". Changer de profil");
  $$("#d-profils button[data-p] .d-val").forEach(v=>{v.style.visibility=v.closest("button").getAttribute("aria-checked")==="true"?"visible":"hidden"})}
new MutationObserver(majAvatar).observe(document.body,{attributes:true,attributeFilter:["class"]});
if(profils)new MutationObserver(majAvatar).observe(profils,{attributes:true,subtree:true,attributeFilter:["aria-checked"]});
majAvatar();
$("#d-avatar").addEventListener("click",()=>{majAvatar();fProfil.showModal()});

/* ---------- « Plus » : feuille groupée ; Médiathèque, Séance, Aide y sont rangées ---------- */
const mp=$("#menu-plus"),bp=$("#onglet-plus");
if(bp){bp.innerHTML=`${ico("ellipsis")}<span>Plus</span>`;bp.setAttribute("aria-label","Plus : Demandes, Pour toi, Mes notes, Gardés, Bilan, Santé, Réglages, Aide")   /* decisions-20261226 : Collections, Séance et Médiathèque ne sont plus dans Plus (25/12) */}
function rangerPlus(){
  if(!mp||mp.dataset.d)return;mp.dataset.d="1";
  const coll=document.createElement("a");coll.href="#collections";coll.dataset.mv="collections";
  coll.innerHTML=`${ico("layout-grid")}<span>Collections<small>Sagas, réalisateurs, vitrines image et son</small></span>`;
  const g1=document.createElement("div");g1.className="d-liste";
  const g2=document.createElement("div");g2.className="d-liste";
  const g3=document.createElement("div");g3.className="d-liste";
  const notes=[...mp.querySelectorAll("a")].find(a=>!a.dataset.mv);
  [coll,notes,mp.querySelector('a[data-mv="gardes"]'),mp.querySelector('a[data-mv="bilan"]')].forEach(a=>{if(a)g1.appendChild(a)});
  const se=$("#seance"),om=$("#ombi"),ai=$("#b-aide");
  if(se){se.innerHTML=`${ico("clapperboard")}<span>Séance de la semaine<small>Bandes-annonces des sorties</small></span>`;g2.appendChild(se)}
  if(om){om.innerHTML=`${ico("external-link")}<span>Catalogue complet<small>Tout le catalogue, dans un nouvel onglet</small></span>`;om.setAttribute("aria-label","Catalogue complet, dans un nouvel onglet");g2.appendChild(om)}
  if(ai){ai.innerHTML=`${ico("circle-help")}<span>Aide<small>Comment faire… et quoi de neuf</small></span>`;g3.appendChild(ai)}
  mp.innerHTML=`<button type="button" class="d-poignee" aria-label="Fermer"></button>`;
  mp.append(g1,g2,g3);
  mp.querySelector(".d-poignee").addEventListener("click",()=>fermerPlus());
  [se,om,ai].forEach(x=>{if(x)x.addEventListener("click",()=>setTimeout(fermerPlus,0))});
}
const voile=document.createElement("div");voile.id="d-voile";voile.hidden=true;document.body.appendChild(voile);
function fermerPlus(){if(mp&&!mp.hidden){mp.hidden=true;if(bp)bp.setAttribute("aria-expanded","false")}}
voile.addEventListener("click",fermerPlus);
let couchePlus=null;
if(mp)new MutationObserver(()=>{
  voile.hidden=mp.hidden||matchMedia("(min-width:900px)").matches;
  if(!mp.hidden&&!couchePlus){couchePlus={fermer:fermerPlus};pousser(couchePlus)}
  else if(mp.hidden&&couchePlus){const c=couchePlus;couchePlus=null;retirer(c)}
}).observe(mp,{attributes:true,attributeFilter:["hidden"]});
/* vus.js ajoute « Mes notes » au chargement : on range après lui */
setTimeout(rangerPlus,0);addEventListener("load",rangerPlus);

/* ---------- recherche derrière la loupe ---------- */
const rech=$(".recherche"),q=$("#q");
if(rech&&q){
  const champ=document.createElement("div");champ.className="d-champ";
  [...rech.children].forEach(x=>champ.appendChild(x));rech.appendChild(champ);
  q.placeholder="Film, série ou fonction";
  const an=document.createElement("button");an.type="button";an.id="d-annuler";an.textContent="Annuler";rech.appendChild(an);
  an.addEventListener("click",()=>quitterRecherche());
  q.addEventListener("keydown",e=>{if(e.key==="Escape"){e.preventDefault();quitterRecherche()}});
}
const panneau=document.createElement("div");panneau.id="d-panneau";
panneau.innerHTML=`<div class="d-raccourcis"></div>`;
$("main").insertBefore(panneau,$("main").firstChild);
{const ab=$("#as-barre");if(ab)panneau.appendChild(ab)}
let coucheRech=null,DEPART=null;
/* parcours-20261227 : « Annuler », Échap et le retour du téléphone rendent la page là où elle était ; « Aller à » et les onglets gardent leur propre position */
function quitterRecherche(parRetour){
  const d=DEPART;fermerRecherche(parRetour);if(!d)return;
  /* 28/12 (session-page) : la page retrouve sa hauteur en plusieurs temps (résultats effacés, rangées redessinées) : on replace jusqu'à 1,2 s,
     tant que la place n'est pas atteinte et que la personne n'a pas fait défiler elle-même */
  let fini=false;const stop=()=>{fini=true};addEventListener("touchstart",stop,{once:true,passive:true});addEventListener("wheel",stop,{once:true,passive:true});
  const f=()=>{if(fini||document.body.classList.contains("d-cherche")||(document.body.dataset.vue||"accueil")!==d.vue)return;
    if(Math.abs(scrollY-d.y)>2)scrollTo({top:d.y,behavior:"instant"});if(Math.abs(scrollY-d.y)<=2&&performance.now()-t0>300)fini=true};
  const t0=performance.now();f();requestAnimationFrame(f);for(const ms of [80,160,300,500,800,1200])setTimeout(f,ms);setTimeout(()=>{fini=true;removeEventListener("touchstart",stop);removeEventListener("wheel",stop)},1300);
}
function ouvrirRecherche(){
  if(!document.body.classList.contains("d-cherche"))DEPART={y:scrollY,vue:document.body.dataset.vue||"accueil"};
  document.body.classList.add("d-cherche");titreEcran();
  $$("nav.vues [aria-current]").forEach(x=>{x.dataset.dCour=x.getAttribute("aria-current");x.removeAttribute("aria-current")});   /* revue design n° 14 : aucun onglet allumé en recherche */
  const ab=$("#as-barre");if(ab&&ab.parentNode!==panneau)panneau.appendChild(ab);
  raccourcis();q.focus();scrollTo({top:0});
  if(!coucheRech){coucheRech={fermer:()=>quitterRecherche(true)};pousser(coucheRech)}
}
function fermerRecherche(parRetour){
  DEPART=null;
  if(q.value){const ef=$("#effacer");if(ef)ef.click();else{q.value="";q.dispatchEvent(new Event("input"))}}
  document.body.classList.remove("d-cherche");titreEcran();q.blur();
  $$("nav.vues [data-d-cour]").forEach(x=>{if(!x.hasAttribute("aria-current"))x.setAttribute("aria-current",x.dataset.dCour);delete x.dataset.dCour});
  if(coucheRech&&parRetour!==true){const c=coucheRech;coucheRech=null;retirer(c)}else coucheRech=null;
}
window.designRecherche={ouvrir:ouvrirRecherche,fermer:fermerRecherche};
$("#d-loupe").addEventListener("click",ouvrirRecherche);
/* l'onglet « Chercher » (profil Enfants, PC) et toute mise au point de #q ouvrent la même recherche */
if(q)q.addEventListener("focus",()=>{if(!document.body.classList.contains("d-cherche"))ouvrirRecherche()});
/* fonctions trouvables par la recherche */
const enfants=()=>document.body.classList.contains("enfants");
const allerVue=v=>()=>{fermerRecherche();const a=document.querySelector(`nav.vues a[data-v="${v}"]`);if(a)a.click()};
const allerPlus=v=>()=>{const a=document.querySelector(`#menu-plus [data-mv="${v}"]`);fermerRecherche();if(a)a.click()};   /* même geste que l'entrée de « Plus » */
/* L3-navigation (27/12) : feuille ouverte après la fermeture de la recherche (même délai que Réglages), si son script est chargé */
const apresRech=(nom,...a)=>()=>{fermerRecherche();setTimeout(()=>{const f=window[nom];if(typeof f==="function")f(...a);else msg("Pas encore prêt : réessaie dans un instant.")},60)};
/* j : absent du profil Enfants (cet écran n'existe pas chez lui) ; te : nom de l'onglet chez les enfants */
const FONCTIONS=[];   /* 28/12 (session-moonlight) : la liste des fonctions arrive avec design_suite.js (second paquet) : FONCTIONS.pret ; les push plus bas gardent leur place (après elle) */
const nrm=s=>String(s||"").normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase().replace(/[^a-z0-9]+/g," ").trim();
function raccourcis(){
  const z=panneau.querySelector(".d-raccourcis");if(!z)return;
  if(!FONCTIONS.pret){z.classList.add("d-vide");z.innerHTML="";if(window.bouchons)window.bouchons.attendre();return}
  const v=nrm(q&&q.value),mots=v.split(" ").filter(x=>x.length>=3);
  let L=FONCTIONS.filter(x=>!(x.j&&enfants()));
  if(v)L=L.filter(x=>mots.length&&mots.some(w=>x.m.split(" ").some(k=>k.startsWith(w))));
  else L=L.slice(0,6);
  z.classList.toggle("d-vide",!L.length);
  z.innerHTML=L.length?`<div class="d-groupe-t">${v?"Fonctions":"Aller à"}</div><div class="d-liste">${L.map(x=>`<button type="button" class="d-ligne d-chev" data-fn="${FONCTIONS.indexOf(x)}">${ico(x.i)}<span class="d-lib">${enfants()&&x.te||x.t}<small>${x.s}</small></span></button>`).join("")}</div>`:"";
}
panneau.addEventListener("click",e=>{const b=e.target.closest("[data-fn]");if(b){const x=FONCTIONS[+b.dataset.fn];if(x)x.f()}});
if(q)q.addEventListener("input",raccourcis);

/* ---------- accueil : sous-titres de rangée derrière (i) ---------- */
function aidesRangees(racine){
  $$("section>p.sous",racine||document).forEach(p=>{
    const s=p.parentNode,h=s.querySelector(":scope>h2");if(!h||p.dataset.dAide||p.closest("#d-panneau"))return;
    if(!p.textContent.trim())return;
    p.dataset.dAide="1";p.classList.add("d-bulle");p.hidden=true;if(!p.id)p.id="d-sous-"+(++NA);
    const b=document.createElement("button");b.type="button";b.className="d-aide";b.setAttribute("aria-expanded","false");b.setAttribute("aria-controls",p.id);
    b.setAttribute("aria-label","À propos de « "+(h.firstChild&&h.firstChild.textContent||"cette rangée").trim()+" »");b.innerHTML=ico("info");
    b.addEventListener("click",e=>{e.stopPropagation();p.hidden=!p.hidden;b.setAttribute("aria-expanded",String(!p.hidden))});
    const n=h.querySelector(".n");(n||h.firstChild).after?(n||h.firstChild).after(b):h.appendChild(b);
  });
}
aidesRangees();
new MutationObserver(()=>{clearTimeout(aidesRangees.t);aidesRangees.t=setTimeout(()=>aidesRangees(),200)}).observe($("main"),{childList:true,subtree:true});

/* ---------- accueil : « À la une » (titre arrivé le plus récent, en 4K de préférence) ---------- */
const une=document.createElement("section");une.id="d-une";une.setAttribute("aria-label","À la une");
une.innerHTML=`<div class="d-une-img d-une-attente" aria-hidden="true"></div>`;   /* revue fluidité (3) : place réservée dès le départ (pas de saut) */
const va=$("#vue-accueil");if(va)va.insertBefore(une,va.firstChild);
/* pwa-qualite-20261223 : « original » (3840 px, ~500 Ko) seulement si l'écran en affiche plus de 1 470 points ; sinon w1280 (~70 Ko) */
const grand=u=>/image\.tmdb\.org\/t\/p\/w\d+\//.test(u||"")?u.replace(/\/t\/p\/w\d+\//,matchMedia("(min-width:900px)").matches&&Math.min(innerWidth,1600)*(devicePixelRatio||1)>1472?"/t/p/original/":"/t/p/w1280/"):u;
let uneCle="";
/* pwa-suite-20261224 (demande de jmorin : « plusieurs propositions à la une, plus dynamique ») : 5 à 7 propositions calculées par la station
   (/w/une : reprise, nouvel épisode, demande arrivée, nouveauté, Ma liste, goûts, saison, séance, à l'affiche), stables pendant un créneau de
   4 h, chacune avec sa raison et UN bouton doré selon l'état. Défilement lent (9 s) qui s'arrête au toucher, au survol, pendant la saisie,
   page cachée, fiche ou récap ouvert, bande-annonce en cours, « réduire les animations », ou si Réglages › À la une › Fixe.
   Glissement au doigt, flèches (PC et clavier), points. Repli : l'ancienne une (arrivées récentes) tant que /w/une n'a pas répondu. */
let uneI=0,uneMin=null,UNE_SRV=null,unePause=0,uneT=0;
const uneAuto=()=>{try{return localStorage.getItem("une-auto")!=="0"}catch(e){return true}};
const uneCopie=()=>"une-copie:"+(typeof stock!=="undefined"&&stock.get?(stock.get("qui")||""):"")+":"+profil;
try{const c=JSON.parse(localStorage.getItem(uneCopie())||"null");if(c&&Date.now()/1000-c.calcule<4*3600)UNE_SRV=c.items}catch(e){}
function chargerUne(){
  if(Date.now()-uneT<10*60*1000&&UNE_SRV)return;uneT=Date.now();
  fetch("/w/une?profil="+encodeURIComponent(profil),{credentials:"same-origin"}).then(r=>r.ok?r.json():null).then(d=>{
    if(!d||!d.ok||!Array.isArray(d.items))return;
    const avant=JSON.stringify(UNE_SRV||[]),apres=JSON.stringify(d.items);
    try{localStorage.setItem(uneCopie(),JSON.stringify({calcule:d.calcule,items:d.items}))}catch(e){}
    if(avant===apres)return;UNE_SRV=d.items;uneI=0;uneCle="";rendreUne()}).catch(()=>{});
}
document.addEventListener("retour-app",()=>chargerUne());   /* lot A 26/12 : retour au premier plan limité (page.html) */
document.addEventListener("click",e=>{const b=e.target.closest("[data-une-i]");if(b){uneI=+b.dataset.uneI;unePause=Date.now();rendreUne(true)}
  const f=e.target.closest("[data-une-dir]");if(f){uneI+=+f.dataset.uneDir;unePause=Date.now();rendreUne(true)}});
une.addEventListener("pointerenter",e=>{if(e.pointerType==="mouse")une.dataset.survol="1"});
une.addEventListener("pointerleave",()=>{delete une.dataset.survol});
une.addEventListener("keydown",e=>{if(e.key==="ArrowRight"||e.key==="ArrowLeft"){if(e.target.closest("input,textarea"))return;uneI+=e.key==="ArrowRight"?1:-1;unePause=Date.now();rendreUne(true);e.preventDefault()}});
{let x0=null,y0=0;une.addEventListener("pointerdown",e=>{unePause=Date.now();une.dataset.arret="1";if(e.pointerType!=="mouse"){x0=e.clientX;y0=e.clientY}},{passive:true});
 une.addEventListener("pointerup",e=>{if(x0==null)return;const dx=e.clientX-x0,dy=e.clientY-y0;x0=null;if(Math.abs(dx)>48&&Math.abs(dx)>Math.abs(dy)*1.5){uneI+=dx<0?1:-1;rendreUne(true)}},{passive:true});
 une.addEventListener("pointercancel",()=>{x0=null},{passive:true})}
function uneArretee(){
  return document.hidden||une.hidden||!va||va.hidden||document.body.classList.contains("d-cherche")||   /* une autre vue ou la recherche est affichée : la une ne tourne pas */
    !uneAuto()||matchMedia("(prefers-reduced-motion: reduce)").matches||Date.now()-unePause<20000||une.dataset.survol||
    document.querySelector("dialog[open], #recap:not([hidden])")||une.querySelector(".af-video")||une.contains(document.activeElement)||
    (document.activeElement&&document.activeElement.matches&&document.activeElement.matches("input,textarea,select"));
}
/* revue client 29/12 (n° 6) : arrêtée, la une ne se réarme plus (avant : un tour toutes les 9 s sans fin, data-arret réécrit à chaque tour, « Fixe »
   relancé par chaque rendreVue) ; elle repart sur l'événement qui lève l'arrêt (uneRelancer), et après un geste au bout des 20 s de pause, une fois */
function uneArreter(){
  clearTimeout(uneMin);uneMin=null;
  if(une.dataset.arret!=="1")une.dataset.arret="1";
  const p=20000-(Date.now()-unePause);
  if(p>0&&uneAuto())uneMin=setTimeout(()=>{uneMin=null;uneRelancer()},p+50);
  const v=une.querySelector(".af-video");if(v&&!v.dataset.uneSuit){v.dataset.uneSuit="1";const f=()=>setTimeout(uneRelancer,1400);v.addEventListener("ended",f,{once:true});v.addEventListener("emptied",f,{once:true})}
}
function uneSuivante(){
  clearTimeout(uneMin);uneMin=null;
  if(uneArretee())return uneArreter();
  uneMin=setTimeout(()=>{uneMin=null;if(uneArretee())return uneArreter();uneI++;rendreUne()},9000);
  /* lot 3 : segment de progression (9 s) relancé à chaque attente ; plein et immobile quand le défilement est arrêté */
  delete une.dataset.arret;const on=une.querySelector(".d-une-pt.on");if(on){on.classList.remove("on");void on.offsetWidth;on.classList.add("on")}
}
function uneRelancer(){if(!uneMin&&!une.hidden&&uneListe().length>1&&!uneArretee())uneSuivante()}
document.addEventListener("visibilitychange",()=>{if(document.hidden){clearTimeout(uneMin);uneMin=null}else uneRelancer()});
["hashchange","popstate"].forEach(n=>addEventListener(n,()=>setTimeout(uneRelancer,0)));
["click","focusout","close","keyup"].forEach(n=>document.addEventListener(n,()=>setTimeout(uneRelancer,0),true));   /* gestes : fenêtre fermée, vue ou recherche quittée, champ quitté */
une.addEventListener("pointerleave",()=>setTimeout(uneRelancer,0));
{const m=matchMedia("(prefers-reduced-motion: reduce)");if(m.addEventListener)m.addEventListener("change",()=>{if(m.matches)uneArreter();else uneRelancer()})}
function uneListe(){
  if(UNE_SRV&&UNE_SRV.length)return UNE_SRV;
  let L=[];try{L=(VUE&&VUE.demandes||[]).filter(d=>d.section==="recents"&&urlOk(d.fanart))}catch(e){}
  return [...L.filter(d=>(d.badges||[]).includes("4K")),...L.filter(d=>!(d.badges||[]).includes("4K"))].slice(0,5)
    .map(d=>Object.assign({},d,{raison:"Arrivé "+(d.demande_le?"le "+d.demande_le:"récemment"),bouton:d.type==="movie"?{libelle:"Lire sur la TV",action:"tv"}:{libelle:"Détails",action:"fiche"}}));
}
function rendreUne(manuel){
  chargerUne();
  const L=uneListe();
  if(!L.length){if((VUE&&VUE.demandes)||UNE_SRV)une.hidden=true;return}
  uneI=((uneI%L.length)+L.length)%L.length;const o=L[uneI];
  if(L.length>1)uneSuivante();
  const k=typeof garder==="function"?garder(Object.assign({},o,{_m:"une"})):"";
  const pc=matchMedia("(min-width:700px)").matches;
  const cle=o.type+o.tmdb+(pc?"pc":"")+L.length;   /* pwa-design-20261223b : image large dès l'iPad portrait */if(cle===uneCle&&!une.hidden)return;uneCle=cle;
  const tech=(o.badges||[]).filter(b=>/4K|Dolby Vision|HDR|Atmos/.test(b)).map(b=>b).slice(0,3).join(" · ");
  const loc=o.local&&typeof o.local==="object"?o.local:{};   /* lot Accueil : image en paysage, logo et teinte de la station d'abord */
  const fond=urlOk(loc.paysage)||urlOk(o.fanart),aff=urlOk(loc.affiche_g)||urlOk(o.poster);
  const src=pc?(fond?grand(fond):aff):(fond?fond.replace(/\/t\/p\/(w\d+|original)\//,"/t/p/w1280/"):aff);   /* lot C n° 3 : sur téléphone, l'image large recadrée en 4:5 (sans titre imprimé) ; l'affiche en repli */
  une.classList.toggle("d-une-large",!pc&&!!fond);
  const bt=o.bouton||{libelle:"Détails",action:"fiche"};
  const ico_={tv:"tv",demander:"plus",fiche:"info"}[bt.action]||"info";
  const prim=bt.action==="tv"?`<button type="button" class="prim" id="d-une-tv">${ico("tv")} ${esc(bt.libelle)}</button>`:
    bt.action==="demander"?`<button type="button" class="prim" data-a="demander" data-k="${k}">${ico(ico_)} ${esc(bt.libelle)}</button>`:
    `<button type="button" class="prim" data-a="fiche" data-k="${k}">${ico("info")} ${esc(bt.libelle)}</button>`;
  let enListe=false;try{enListe=(LISTE.items||[]).some(x=>x.type===o.type&&+x.tmdb===+o.tmdb)}catch(e){}
  const plus=document.body.classList.contains("enfants")?"":`<button type="button" class="d-rond" data-une-liste data-a="${enListe?"liste_retirer":"liste_ajouter"}" data-k="${k}" aria-pressed="${enListe}" aria-label="${enListe?"Retirer de Ma liste":"Ajouter à Ma liste"}" title="Ma liste">${ico(enListe?"check":"plus")}</button>`;
  const det=plus+(bt.action==="fiche"?"":`<button type="button" class="d-rond" data-a="fiche" data-k="${k}" aria-label="Détails" title="Détails">${ico("info")}</button>`);
  const logo=urlOk(loc.logo)&&!(typeof loc.logo_clair==="number"&&loc.logo_clair<.35)?loc.logo:"";   /* logo sombre sur le voile noir : titre en texte */
  une.setAttribute("aria-roledescription","carrousel");
  const ancI=une.querySelector(".d-une-img img:not(.d-une-anc)"),ancSrc=ancI&&!une.hidden?(ancI.currentSrc||ancI.src):"";   /* lot 3 : fondu enchaîné 480 ms */
  une.innerHTML=`<div class="d-une-img"${loc.couleur?` style="background-color:${esc(loc.couleur)}"`:""}><img src="${esc(src)}" alt="" decoding="async" fetchpriority="high"${pc?' sizes="100vw"':""}></div>
   <div class="d-une-txt" role="group" aria-roledescription="proposition" aria-label="${uneI+1} sur ${L.length} : ${esc(o.titre)}"><div class="d-une-sur">${esc(o.raison||"À la une")}</div><h2>${logo?`<img class="af-logo" src="${esc(logo)}" alt="" decoding="async"><span class="af-cache">${esc(o.titre)}</span>`:`<span class="d-une-t">${esc(o.titre)}</span>`}</h2>
   <p class="d-une-m">${o.type==="tv"?"Série":"Film"}${o.annee?" · "+(+o.annee||esc(o.annee)):""}${tech?" · "+esc(tech):""}</p>
   <div class="d-une-bt">${prim}${det}</div>
   ${L.length>1?`<div class="d-une-pts" role="group" aria-label="Choisir une proposition">${L.map((x,i)=>`<button type="button" class="d-une-pt${i===uneI?" on":""}" data-une-i="${i}" aria-label="${i+1} : ${esc(x.titre)}"${i===uneI?' aria-current="true"':""}></button>`).join("")}</div>`:""}</div>
   ${L.length>1?`<button type="button" class="d-une-fl d-une-g" data-une-dir="-1" aria-label="Proposition précédente">${ico("chevron-right")}</button><button type="button" class="d-une-fl d-une-d" data-une-dir="1" aria-label="Proposition suivante">${ico("chevron-right")}</button>`:""}
   <p class="d-une-annonce" aria-live="${manuel?"polite":"off"}">${esc(o.titre)}</p>`;
  une.hidden=false;
  une.querySelectorAll(".d-une-pt").forEach((p,i)=>p.classList.toggle("vu",i<uneI));
  if(ancSrc&&!matchMedia("(prefers-reduced-motion: reduce)").matches){
    const z=une.querySelector(".d-une-img"),nv=z&&z.querySelector("img");
    if(z&&nv&&ancSrc!==nv.src){const a=document.createElement("img");a.className="d-une-anc";a.alt="";a.src=ancSrc;nv.style.animation="none";z.appendChild(a);
      a.addEventListener("animationend",()=>a.remove());setTimeout(()=>a.remove(),900);
      const tx=une.querySelector(".d-une-txt");if(tx)tx.classList.add("d-entre")}
  }
  if(uneArretee()&&une.dataset.arret!=="1")une.dataset.arret="1";
  const img=une.querySelector(".d-une-img img");img.onerror=()=>{const r=pc?(aff||fond):(aff||fond);if(r&&img.src!==r){une.classList.remove("d-une-large");img.src=r}};
  {const lg=une.querySelector("h2 .af-logo");if(lg)lg.onerror=()=>{const h=lg.closest("h2");if(h)h.innerHTML=`<span class="d-une-t">${esc(o.titre)}</span>`}}
  const b=une.querySelector("#d-une-tv");if(b)b.addEventListener("click",()=>{if(window.lireTV)window.lireTV(o,bt.s??null,bt.e??null,b)});
  /* image suivante préchargée (pas de flash au changement) */
  const n=L[(uneI+1)%L.length];if(n&&n!==o){const nl=n.local&&urlOk(n.local.paysage),u=nl||(urlOk(n.fanart)?grand(n.fanart).replace(pc?/^$/:/\/t\/p\/original\//,"/t/p/w1280/"):urlOk(n.poster));if(n.local&&urlOk(n.local.logo)){const g=new Image();g.decoding="async";g.src=n.local.logo}if(u){const p=new Image();p.decoding="async";p.src=u}}
}

/* ---------- En cours : une ligne par demande ; détail (étapes, explication, actions) en feuille ---------- */
const AVENIR=/^(Pas encore sorti|Au cinéma)/;
/* Trident arrivé, bloqué au rangement : « att » (bonne nouvelle qui attend une décision : doré), « err » (fusion en échec : rouge), « » sinon */
function tfAtt(d){const tr=d&&d.code==="bloque"&&d.trident;if(!tr||typeof tr.court!=="string"||!tr.court)return "";const f=tr.fusion;return f&&typeof f==="object"&&f.etat==="erreur"?"err":"att"}
function libelleEtat(d){
  if(d.code==="bloque"&&d.trident&&typeof d.trident.court==="string"&&d.trident.court)return {t:d.trident.court,s:""};   /* trident-textes-20261229 */
  if(d.a_venir||(d.code==="introuvable"&&AVENIR.test(d.etat||"")))return {t:"À venir",s:d.etat};
  if(d.code==="introuvable")return {t:"Pas encore trouvé",s:""};
  return {t:d.etat,s:""};
}
window.carteEnCours=function(d){
  const k=garder(d),E=libelleEtat(d),dl=d.code==="telechargement"||d.code==="import";
  const img=urlOk(d.poster)?`<img src="${esc(d.poster)}" alt="" loading="lazy">`:"";
  return `<article class="carte d-dem c-${esc(d.code)}${tfAtt(d)==="att"?" tf-att":""}" data-n="${esc(norm(d.titre))}" data-dem="${k}">
   <button type="button" class="aff d-aff" data-a="fiche" data-k="${k}" aria-label="Fiche de ${esc(d.titre)}">${img}</button>
   <div class="d-corps"><h3 class="titre d-t">${esc(d.titre)}</h3>
    <div class="d-e"><span class="d-pt" aria-hidden="true"></span><span>${dl?(+d.progres||0)+" % · ":""}${esc(E.t)}${E.s&&E.s!==E.t?" · "+esc(E.s.replace(AVENIR,"").replace(/^[\s(]+|[)]+$/g,"")||""):""}</span>${d.repli?`<span class="d-badge-repli">Version de repli</span>`:""}</div>
    ${dl?`<div class="barre"><i style="width:${+d.progres||0}%"></i></div>`:""}</div>
   <button type="button" class="d-ouvrir" data-dem-ouvrir="${k}" aria-label="Détail de la demande ${esc(d.titre)} : étapes, pourquoi, actions">${ico("chevron-right")}</button></article>`;
};
const AIDE_INTROUVABLE_FILM="Pas encore trouvé en cache : nouvel essai toutes les 12 h ; après 24 h, une version correcte est prise si elle existe, puis remplacée par une meilleure.";
function detailDemande(k,sans){
  const d=CARTES.get(k);if(!d)return;
  const colis=window.designInterne.suiviColis;if(!colis&&!sans&&window.bouchons&&!window.bouchons.pret){window.bouchons.attendre().then(()=>detailDemande(k,1));return}
  const f=feuille("d-demande",d.titre||"Demande");
  const E=libelleEtat(d);
  let pourquoi="";
  if(E.t==="À venir")pourquoi=`${esc(E.s||"")}. Le titre se télécharge tout seul à sa sortie en vidéo ; une notification arrive alors sur le téléphone.`;
  else if(d.code==="introuvable")pourquoi=d.type==="movie"?AIDE_INTROUVABLE_FILM:"Pas encore trouvé : une nouvelle recherche est faite automatiquement et régulièrement ; rien à faire de ton côté.";
  else if(d.code==="attente")pourquoi="Une version a été trouvée ; la station attend 30 min au cas où une meilleure arrive, puis la prend.";
  else if(d.code==="echec")pourquoi="Le téléchargement a échoué. « Relancer la recherche » essaie une autre version.";
  else if(d.code==="bloque"&&d.trident&&typeof d.trident.court==="string"&&d.trident.court)pourquoi=typeof d.trident.detail==="string"&&d.trident.detail?esc(d.trident.detail)+(/[.!?]$/.test(d.trident.detail)?"":"."):"";   /* trident-textes-20261229 : la phrase courte est déjà en tête et dans la frise : « Et ensuite ? » commence par la suite */
  else if(d.code==="bloque")pourquoi=(d.blocage?"Le titre est arrivé mais n'a pas pu être rangé : "+esc(d.blocage)+". ":"Cette demande est bloquée. ")+"La station a besoin d'un coup de main : préviens l'administrateur."+(d.amelioration?" Ta copie actuelle reste en place.":"");   /* chaine-page-20261228 */
  if(d.repli)pourquoi+=(pourquoi?" ":"")+"Version de repli : une meilleure est recherchée ; elle remplacera celle-ci dès qu'elle sera trouvée.";
  const tfB=!!tfHtml(d)&&!!d.trident.fusion.bouton;   /* « Fusionner » présent : il devient l'action principale, la bande-annonce passe en secondaire (cette feuille seulement) */
  let act=`<button type="button"${tfB?"":' class="ba"'} data-a="ba" data-k="${k}">${ico("play")} Bande-annonce</button><button type="button" data-a="fiche" data-k="${k}">${ico("info")} Fiche du titre</button>`;
  if(!d.amelioration){act+=`<button type="button" data-a="relancer" data-k="${k}">${ico("rotate-cw")} Relancer la recherche</button>`;
    if(!enfants())act+=`<button type="button" class="danger" data-a="annuler" data-k="${k}">${ico("x")} Annuler la demande</button>`}
  /* pwa-design-20261223b C3 : étapes en suivi de colis + « Et ensuite ? » (suiviColis, plus bas) à la place de la barre d'étapes */
  f.querySelector(".d-feuille-c").innerHTML=`<div class="d-dem-feuille"><p class="d-etat">${(d.code==="telechargement"||d.code==="import")?(+d.progres||0)+" % · ":""}${esc(E.t)}</p>
    ${colis?colis(d,pourquoi):""}
    ${d.repli?`<p><span class="d-badge-repli">Version de repli : une meilleure est recherchée</span></p>`:""}
    ${d.raison?`<p class="sous">${esc(d.raison)}</p>`:""}
    <p class="detail">${typeTxt(d.type)}${d.demande_le?" · demandé le "+esc(d.demande_le):""}${d.langue_prevue?" · "+esc(d.langue_prevue):""}</p>
    ${tfHtml(d)}${window.rangerHtml?window.rangerHtml(d):""}<div class="actions">${act}</div></div>`;
  if(!f.open)f.showModal();
}
/* trident-bouton-20261229 : « Fusionner » (profil Parent seulement, jamais Enfants ; le serveur refuse aussi) : dépose une demande, la station fusionne et dit l'état */
function tfHtml(d){const f=d&&d.trident&&d.trident.fusion;if(!f||typeof f.dl!=="string"||enfants()||(window.QUI||"parent")!=="parent")return "";
  return `<div class="d-tf" data-tf="${esc(f.dl)}" data-tf-t="${esc(d.titre||"")}">${f.libelle?`<p class="d-tf-e${f.etat==="erreur"?" d-tf-err":""}" role="status"><b>${esc(f.libelle)}</b>${f.raison?" · "+esc(f.raison):""}</p>`:""}${f.bouton?`<div class="actions"><button type="button" class="prim" data-tf-b>${ico("hard-drive")} <span>Fusionner avec ta copie</span></button></div>`:""}</div>`}
document.addEventListener("click",async e=>{const b=e.target.closest("[data-tf-b]"),z=b&&b.closest("[data-tf]");if(!z||b.disabled)return;
  b.disabled=true;const t=z.dataset.tfT;
  if(!await confirmerPage(`Fusionner « ${t||"ce titre"} » avec ta copie du Trident ?\nImage, VO et sous-titres du nouveau fichier ; ta VF est gardée. L'ancienne copie est mise de côté, jamais supprimée. La station vérifie d'abord, puis fusionne : plusieurs minutes.`)){b.disabled=false;return}
  b.setAttribute("aria-busy","true");b.querySelector("span").textContent="Envoi…";let r=null;
  try{const x=await fetch("/w/trident/fusion",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify({download_id:z.dataset.tf})});r=await x.json()}catch(_){}
  const m=r&&typeof r.message==="string"&&r.message?r.message:"Station injoignable : nouvel essai possible dans un moment.";
  if(r&&r.fusion&&typeof r.fusion==="object"){const n=document.createElement("div");n.innerHTML=tfHtml({titre:t,trident:{fusion:r.fusion}});z.replaceWith(n.firstChild||document.createTextNode(""))}
  else if(r&&r.ok===false&&(r.refuse||r.absent||r.enfants)){z.innerHTML=`<p class="d-tf-e" role="status">${esc(m)}</p>`}
  else{b.disabled=false;b.removeAttribute("aria-busy");b.querySelector("span").textContent="Fusionner avec ta copie";
    /* 29/12 : le toast #msg reste sous la feuille modale : l'échec s'écrit aussi dans la feuille */
    let p=z.querySelector(".d-tf-err");if(!p){p=document.createElement("p");p.className="d-tf-e d-tf-err";p.setAttribute("role","alert");z.insertBefore(p,z.querySelector(".actions"))}p.textContent=m}
  msg(m,r&&r.ok?"":"err")});
document.addEventListener("click",e=>{
  const o=e.target.closest("[data-dem-ouvrir]");if(o){e.preventDefault();detailDemande(o.dataset.demOuvrir);return}
  const l=e.target.closest(".carte.d-dem");if(l&&!e.target.closest("button,a"))detailDemande(l.dataset.dem);
  /* une action lancée depuis une feuille la ferme (le message apparaît sur la page) */
  const a=e.target.closest("dialog.d-feuille [data-a]");if(a){const dl=a.closest("dialog");setTimeout(()=>{if(dl.open&&!["relancer","annuler"].includes(a.dataset.a))dl.close()},0)}
},true);
/* repères techniques compacts : « Dolby Vision » -> « DV » (libellé complet au survol) */
window.badgesTech=l=>(l||[]).map(b=>{const fel=b==="DV FEL"||b==="Dolby Vision FEL";return `<span class="bd ${fel?"fel":"tech"}" title="${esc(b)}">${esc(fel||b==="Dolby Vision"?"DV":b)}</span>`}).join("");   /* lot A 26/12 : « Dolby Vision FEL » (Collections) comme « DV FEL » */
{const prev=window.rendreVue;if(typeof prev==="function")window.rendreVue=function(){const r=prev.apply(this,arguments);try{rendreUne()}catch(e){}return r}}
try{if(VUE&&VUE.demandes&&VUE.demandes.length){rendreVue()}}catch(e){}


/* ======================================================================================================================
   Lot D3 : fiche (film et tête de série)
   - retour en haut à gauche (téléphone), image pleine largeur avec dégradé en bas, plus d'affiche en doublon, titre 28 px ;
   - rangée d'actions sous le titre (Ma liste, Partager…) au lieu d'une barre collante ; l'action principale reste seule en laiton ;
   - replis nommés avec leur résumé à droite : Version et pistes, Sorties, Équipe, Aussi en streaming, Autres façons de regarder, Gérer ce titre ;
   - « Gérer ce titre » en liste groupée (Protéger du ménage, Meilleure qualité, Supprimer en rouge et en dernier, toujours confirmé) ;
   - « Sur ce téléphone » : explication derrière (i) ; un seul mot par notion (Demander, Télécharger = sur ce téléphone, Garder sur le disque…).
   ==================================================================================================================== */
CSS.push(`
#fiche{background:var(--s0);padding:0}
@media(max-width:899px){#fiche{width:100vw;max-width:none;height:100dvh;max-height:none;margin:0;border-radius:0}}
#fiche>.fermer{z-index:5}
@media(max-width:899px){#fiche>.fermer{left:max(8px,env(safe-area-inset-left))!important;right:auto!important;top:max(8px,env(safe-area-inset-top))!important}}
#f-corps .fiche-haut{position:relative;aspect-ratio:16/9;height:auto!important;min-height:0!important;max-height:56vh;background-size:cover;background-position:center 25%}
#f-corps .fiche-haut::after{content:"";position:absolute;inset:auto 0 0 0;top:auto;height:45%;background:linear-gradient(to bottom,transparent,var(--s0));pointer-events:none}
#f-corps .fiche-haut .lire{position:absolute;right:16px;bottom:16px;left:auto;top:auto;transform:none;z-index:1;min-height:44px;padding:0 16px;border-radius:999px;background:rgba(0,0,0,.6)!important;color:var(--t1)!important;font-size:14px}
#f-corps .fiche-in{padding:0 16px!important;margin-top:-8px;position:relative;z-index:1;display:block!important}
#f-corps .fiche-in>img{display:none}
@media(min-width:900px){#f-corps .fiche-in{display:flex!important;gap:24px}#f-corps .fiche-in>img{display:block;width:140px;border-radius:var(--r-s);margin-top:-80px}}
#f-titre{font-size:28px!important;font-weight:600!important;line-height:1.15;margin:0 0 4px}
/* D3 : retouches après contrôle visuel (dégradé en bas seulement, (i) dans le titre de carte, cibles de 44 px) */
#f-options .opt.tel>h4{display:flex;flex-wrap:wrap;align-items:center;column-gap:8px}
#f-options .opt.tel>h4>small{flex-basis:100%;order:3}
#f-options .opt.tel>h4>.d-aide{margin:-12px -10px -12px auto!important;width:44px!important;flex:0 0 44px!important}
#f-options .opt .tete>button:not(.prim){background:var(--s2)!important}
.d-plus-txt{min-width:44px;min-height:44px}
#f-corps details.aud>summary{min-height:44px;display:flex;align-items:center;flex-wrap:wrap;gap:4px}
[data-vu="mes-notes"],[data-vu="retirer-note"]{min-height:44px!important}
.d-plus-txt{padding-left:0!important;padding-right:0!important}
#f-corps p.d-etat>strong{font-weight:500;color:var(--t2)}
#f-corps .fiche-in{position:relative;z-index:1}
#f-corps .tagline{font-size:14px;color:var(--t2);font-style:normal}
#f-corps .fiche-in .meta{font-size:14px;color:var(--t2)}
#f-corps .fiche-in .badges{margin-top:8px}
#f-corps .fiche-act{position:static!important;display:flex;flex-wrap:wrap;gap:8px;background:transparent!important;border:0!important;box-shadow:none!important;padding:12px 16px 4px!important;margin:0!important}
#f-corps .fiche-act button{flex:1 1 0;min-width:0;display:inline-flex;align-items:center;justify-content:center;gap:6px}
#f-corps .fiche-act button.prim{flex:1 1 100%}
#f-corps .fiche-act button[data-a="partager"]{flex:0 0 48px;padding:0}
#f-corps .fiche-act button[data-a="partager"] .txt-p{display:none}
#f-corps .fiche-txt{padding:8px 16px 32px!important}
#f-corps .f-resume{font-size:16px;line-height:1.5;color:var(--t1)}
#f-corps .f-resume.d-court{display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
.d-plus-txt{background:transparent!important;color:var(--t1);min-height:44px;padding:0;font-weight:600;font-size:14px}
#f-options{margin:0 0 8px}
#f-options .choix{display:flex;flex-direction:column;gap:8px}
#f-options .opt{padding:16px!important}
#f-options .opt h4 .pv,#f-corps .legende-pv{display:none!important}
#f-options .opt button{width:100%;margin-top:8px;display:inline-flex;align-items:center;justify-content:center;gap:8px}
.tv-bt.tv-lire,#f-options .tv-bt{background:var(--laiton-fond)!important;color:var(--sur-laiton)!important;border:0!important;font-weight:600;display:inline-flex;align-items:center;justify-content:center;gap:8px;width:100%;margin:0 0 8px!important}
#f-options:has(.tv-bt) .opt button.prim{background:var(--s2)!important;color:var(--t1)!important}
#tel-film .n,#tel-film>p{font-size:14px}
#tel-film .tete{display:flex;gap:8px}#tel-film .tete>*{flex:1 1 0;min-width:0}
#f-corps details.plus{background:var(--s2);border-radius:var(--r);margin-top:8px}
#f-corps details.plus>summary{min-height:48px;display:flex;align-items:center;gap:8px;padding:0 12px;font-weight:600;cursor:pointer}
.d-repli .bloc h4,.d-repli .opt h4{display:none}
.d-liste.d-gerer{background:var(--s2)}
.d-liste.d-gerer .d-ligne{min-height:52px}
.d-liste .garde{display:flex;align-items:center;gap:12px;min-height:52px;padding:8px 16px;color:var(--ok)}
`);
const TXT={"Télécharger":"Demander"};
function ficheVocabulaire(c){
  /* « Télécharger » dans la carte du film = l'ajouter à la médiathèque de la maison : le mot de la maison est « Demander » (Télécharger = sur ce téléphone) */
  $$('#f-options .opt h4',c).forEach(h=>{const t=h.firstChild&&h.querySelector("svg")?h.childNodes[1]:null;
    if(t&&t.nodeType===3&&/^\s*Télécharger\s*$/.test(t.textContent))t.textContent=" Demander "});
  $$('#f-options [data-o="telecharger"]',c).forEach(b=>{if(!b.dataset.dV){b.dataset.dV="1";b.innerHTML=b.innerHTML.replace(/Télécharger( \()?/,(m,p)=>"Demander"+(p||""))}});
  $$('#f-corps .fiche-act [data-a="demander"]',c).forEach(b=>{if(/Demander \(télécharger\)/.test(b.textContent))b.textContent="Demander"});
}
function repli(bloc,titre,resume,id){
  if(!bloc||bloc.closest("details.d-repli"))return null;
  const d=document.createElement("details");d.className="d-repli";if(id)d.id=id;
  d.innerHTML=`<summary><span>${titre}</span><span class="d-res">${resume||""}</span></summary><div class="d-corps"></div>`;
  bloc.before(d);d.querySelector(".d-corps").appendChild(bloc);return d;
}
function ficheReplis(){
  const c=$("#f-corps"),txt=c&&c.querySelector(".fiche-txt");if(!txt||!$("#f-titre"))return;
  const blocs=$$(":scope>.bloc",txt);
  blocs.forEach(b=>{
    const h=b.querySelector(":scope>h4"),t=h?h.textContent.trim():"";
    if(b.classList.contains("gerer"))return;
    if(t==="Qualité et langue"){const q=[...b.querySelectorAll(".bd")].map(x=>x.textContent).slice(0,3).join(" · ")||b.dataset.res||"";repli(b,"Version et pistes",esc(q))}   /* correctif-sintel : sans badge, la langue mesurée */
    else if(t==="Sorties"){const p=b.querySelector(".bonne");repli(b,"Sorties",p?esc(p.textContent.slice(0,40)):"")}
    else if(/^(De |Avec)/.test(t)){const n=[...b.querySelectorAll(".casting>span")].slice(0,2).map(x=>x.firstChild.textContent).join(", ");repli(b,"Équipe",esc(n))}
  });
  const pl=txt.querySelector(":scope>.plates");if(pl&&!pl.closest(".d-repli")){const n=pl.querySelectorAll("span").length-1;repli(pl,"Aussi en streaming",n>0?n+" service"+(n>1?"s":""):"")}
  /* résumé : 3 lignes + « Plus » */
  const r=txt.querySelector(".f-resume");if(r&&!r.dataset.d){r.dataset.d="1";
    if(r.textContent.length>180){r.classList.add("d-court");const b=document.createElement("button");b.type="button";b.className="d-plus-txt";b.textContent="Plus";
      b.addEventListener("click",()=>{const c2=r.classList.toggle("d-court");b.textContent=c2?"Plus":"Moins"});r.after(b)}}
  /* « Gérer ce titre » : liste groupée repliée */
  const g=txt.querySelector(".bloc.gerer");if(g&&!g.closest(".d-repli")){
    const a=g.querySelector(".actions"),L=document.createElement("div");L.className="d-liste d-gerer";
    const ordre=[...a.children].sort((x,y)=>(x.dataset.a==="supprimer")-(y.dataset.a==="supprimer"));
    ordre.forEach(x=>{if(x.tagName==="BUTTON"){x.classList.add("d-ligne");if(x.dataset.a==="supprimer"){x.classList.add("d-destr");x.innerHTML=ico("trash-2")+'<span class="d-lib">Supprimer de la médiathèque<small>Confirmation demandée ; corbeille 14 jours</small></span>'}
      else if(x.dataset.a==="garder")x.innerHTML=ico("archive-x")+'<span class="d-lib">Protéger du ménage<small>Ne sera jamais proposé à la suppression</small></span>';
      else if(x.dataset.a==="ameliorer")x.innerHTML=ico("circle-arrow-up")+'<span class="d-lib">Chercher une meilleure qualité</span>';
      else if(x.dataset.a==="relancer")x.innerHTML=ico("rotate-cw")+'<span class="d-lib">Chercher les épisodes manquants</span>';
      else if(x.dataset.a==="annuler")x.innerHTML=ico("x")+'<span class="d-lib">Ne plus surveiller<small>Rien n\'a été téléchargé</small></span>'}
      L.appendChild(x)});
    a.replaceWith(L);const h4=g.querySelector("h4");if(h4)h4.remove();
    const res=g.querySelector(".garde")?"Protégé":"";repli(g,"Gérer ce titre",res,"d-gerer");
    txt.appendChild(g.closest(".d-repli"));
  }
  /* « Sur ce téléphone » : l'explication passe derrière (i) */
  $$("#f-options .opt.tel:not(.tel-saison)",c).forEach(el=>{const p=el.querySelector(":scope>p.n");const h=el.querySelector(":scope>h4");
    if(p&&h&&!p.dataset.dAide&&!h.querySelector(".d-aide")){const A=aide(p,p.innerHTML,"Explication : Regarder ici et Télécharger");if(A){A.bulle.dataset.dAide="1";p.replaceWith(A.bulle);h.appendChild(A.bouton)}}});
  /* « Autres choix » : même aspect que les replis */
  $$("#f-corps details.plus:not(.d-repli)",c).forEach(d=>{d.classList.add("d-repli");const s=d.querySelector("summary");if(s&&!s.querySelector(".d-res")){s.innerHTML='<span>Autres façons de regarder</span><span class="d-res">'+(d.closest(".tel-saison")?"":"Infuse, Safari")+'</span>'}});   // pwa-flux-20261223 : l'original est en haut ; ici les choix secondaires
  /* pas de jargon au premier niveau : la ligne technique du fichier (remux, HDR, Atmos, poids) et les pistes passent dans « Version et pistes » */
  $$("#f-options .opt",c).forEach(o=>{const h=o.querySelector(":scope>h4");if(!h||!/Dans ta médiathèque/.test(h.textContent)||o.querySelector(":scope>.d-fichier"))return;
    const q=o.querySelector(":scope>.q"),n=o.querySelector(":scope>.n");if(!q)return;const t=q.textContent;
    const res=(/2160p|4K/i.test(t)?"4K":/1080p/.test(t)?"HD 1080p":/720p/.test(t)?"HD 720p":"")+(/HDR|DV|Dolby Vision/i.test(t)?" HDR":"");
    const d=document.createElement("p");d.className="n d-fichier";d.textContent=(res.trim()?res.trim()+" · ":"")+"détail dans « Version et pistes », plus bas";
    q.hidden=true;if(n)n.hidden=true;h.after(d)});
  /* état répété sous le résumé (« Dans ta médiathèque » déjà en badge sous le titre) : masqué ; sinon texte simple, pas un titre */
  $$(":scope>p",txt).forEach(p=>{const st=p.querySelector(":scope>strong:only-child");if(!st||p.classList.length)return;
    const t=st.textContent.trim(),bd=[...c.querySelectorAll(".fiche-in .bd")].map(x=>x.textContent.trim());
    if(bd.includes(t))p.hidden=true;else p.classList.add("d-etat")});
  $$("#o-reg>h4>small",c).forEach(sm=>{if(/AllDebrid/.test(sm.textContent))sm.textContent="lu tout de suite, rien n'est gardé sur la station"});
  ficheVocabulaire(c);
  /* la rangée d'actions monte sous le titre */
  const fa=c.querySelector(".fiche-act"),fi=c.querySelector(".fiche-in");if(fa&&fi&&fi.nextElementSibling!==fa&&!$("#d-principal"))fi.after(fa);   /* pwa-design-20261223b : sous le bouton principal s'il existe */
  if(window.ficheReplisApres)window.ficheReplisApres();   /* pwa-design-20261223b : lot F (bouton principal, Plus d'options) */
}
{const fc=$("#f-corps");if(fc)new MutationObserver(()=>{clearTimeout(ficheReplis.t);ficheReplis.t=setTimeout(ficheReplis,60)}).observe(fc,{childList:true,subtree:true})}
/* bouton de fermeture de la fiche : « Retour » (chevron) sur téléphone */
{const fe=$("#fiche>.fermer");if(fe){const maj=()=>{const tel=matchMedia("(max-width:899px)").matches;fe.innerHTML=ico(tel?"chevron-left":"x");fe.setAttribute("aria-label",tel?"Retour":"Fermer")};maj();matchMedia("(max-width:899px)").addEventListener("change",maj)}}
/* titre surveillé (Bientôt) : « Ne plus surveiller » dans « Gérer ce titre » (les boutons sous les affiches sont retirés) */
{const prev=window.ouvrirFiche;if(typeof prev==="function")window.ouvrirFiche=async function(o){
  const r=await prev.apply(this,arguments);
  try{if(o&&o.section==="bientot"&&o.id!=null&&!enfants()&&$("#f-titre")&&!$("#f-corps .bloc.gerer")){
    const k=garder(o),txt=$("#f-corps .fiche-txt");
    if(txt)txt.insertAdjacentHTML("beforeend",`<div class="bloc gerer"><h4>Gérer ce titre</h4><div class="actions"><button class="danger" data-a="annuler" data-k="${k}">Ne plus surveiller</button></div></div>`)}}catch(e){}
  return r}}


/* ======================================================================================================================
   Lot D4 : série, saison, épisodes
   - épisodes aérés : numéro et état vu, titre, qualité ; une action visible (Lire sur la TV, sinon Regarder) et « Sur ce téléphone » quand le fichier existe, + « … » ;
   - « … » d'un épisode = un seul menu : Lire sur la TV, Regarder en streaming, Télécharger sur ce téléphone, Demander / Me prévenir,
     Garder sur le disque, Détails, puis les actions vu / non vu de vus.js (vusMenuEpisode) ; pas de second menu ;
   - le rond devant le numéro et l'appui long restent des raccourcis vers les actions vu / non vu ;
   - saisons en pastilles qui défilent ; « Saison sur ce téléphone » : explication derrière (i).
   ==================================================================================================================== */
CSS.push(`
#f-options .saisons{display:flex!important;flex-wrap:nowrap!important;overflow-x:auto;gap:8px;padding:2px 0 8px;margin:0 0 8px;scrollbar-width:none}
#f-options .saisons::-webkit-scrollbar{display:none}
#f-options .saisons button{flex:none;min-height:44px;border-radius:999px;padding:0 16px;font-size:14px;background:var(--s2);color:var(--t1)}
#f-options .saisons button[aria-pressed="true"]{background:var(--t1);color:var(--sur-t1)}
#f-options .bloc.eps{background:transparent!important;padding:0!important}
#f-options .bloc.eps>h4{font-size:20px}
#f-options .ep{display:grid!important;grid-template-columns:44px 1fr auto;align-items:center;gap:4px 8px;padding:8px 0!important;border:0!important;box-shadow:inset 0 -1px 0 var(--s3);min-height:64px}
#f-options .ep .no{display:flex;flex-direction:column;align-items:center;gap:2px;font-size:14px;font-weight:600;color:var(--t2)}
#f-options .ep .tt{background:transparent!important;text-align:left;padding:4px 0!important;min-height:44px;display:block;color:var(--t1)}
#f-options .ep .tt b{display:block;font-size:16px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#f-options .ep .tt span{font-size:12px;color:var(--t2);font-weight:400}
#f-options .ep .tt .ok{color:var(--t2)}#f-options .ep .tt .ok svg{display:none}
#f-options .ep .tt .pv{display:none}
#f-options .ep .bt{display:flex;gap:4px;align-items:center}
#f-options .ep .bt>button.d-cache{display:none!important}
#f-options .ep .bt>button{min-width:44px;min-height:44px;width:44px;padding:0;border-radius:999px;background:var(--s2)}
#f-options .ep .bt>button.tvb{background:var(--s2);color:var(--t1)}
#f-options .ep .bt>button.d-plus-ep{background:transparent;color:var(--t2)}
#f-options .ep-det{padding:4px 0 12px 52px!important;font-size:14px;color:var(--t2)}
#f-options .vu-saison{background:var(--s1);border-radius:var(--r);padding:8px 8px 8px 12px}
.d-ep-menu .d-liste{background:var(--s2)}
`);
const MEP={"tvb":{ic:"tv",l:"Lire sur la TV"},"regarder-ep":{ic:"play",l:"Regarder en streaming",s:"Tout de suite, sans rien garder"},
  "tel":{ic:"smartphone",l:"Sur ce téléphone",s:"Regarder ici ou télécharger"},"telecharger-ep":{ic:"plus",l:"Demander l'épisode",s:"Ajouté à la médiathèque"},
  "surveiller":{ic:"bell",l:"Me prévenir à la diffusion",s:"Demandé tout seul à sa sortie"},"garder-ep":{ic:"hard-drive",l:"Garder sur le disque",s:"Copie sur le disque de la station"},
  "retirer-ep":{ic:"x",l:"Ne plus attendre",s:"Il ne sera plus téléchargé ; ce qui est là reste"}};   /* remédiation 27/12 : épisode encore attendu (options.js) */
function cleBouton(b){if(b.classList.contains("tvb"))return "tvb";if(b.dataset.telEp)return "tel";if(b.dataset.g==="garder-ep")return "garder-ep";
  if(b.dataset.o==="telecharger-ep")return b.querySelector('use[href="#i-bell"]')?"surveiller":"telecharger-ep";return b.dataset.o||""}
function episodes(){
  $$("#f-options .ep[data-ep]").forEach(r=>{
    const bt=r.querySelector(".bt");if(!bt)return;
    const bs=[...bt.querySelectorAll(":scope>button:not(.d-plus-ep)")];
    const prio=["tvb","regarder-ep","telecharger-ep","surveiller","tel","garder-ep"];
    let vis=null;for(const p of prio){vis=bs.find(b=>cleBouton(b)===p);if(vis)break}
    const tel=bs.find(b=>cleBouton(b)==="tel");   // « Sur ce téléphone » reste à un toucher (télécharger pour le train)
    bs.forEach(b=>b.classList.toggle("d-cache",b!==vis&&b!==tel));
    let pl=bt.querySelector(".d-plus-ep");
    if(!pl){pl=document.createElement("button");pl.type="button";pl.className="d-plus-ep";pl.innerHTML=ico("ellipsis");bt.appendChild(pl)}
    pl.setAttribute("aria-label","Épisode "+r.dataset.ep+" : toutes les actions (TV, streaming, téléphone, vu / non vu…)");
    /* déplacer seulement si besoin : un déplacement inutile relance les observateurs (boucle sans fin, bouton TV jamais posé par tv.js) */
    if(tel&&tel.nextElementSibling!==pl)bt.insertBefore(tel,pl);
    if(vis&&vis!==tel){const ref=tel||pl;if(vis.nextElementSibling!==ref)bt.insertBefore(vis,ref)}
  });
}
function menuEp(r){
  const e=+r.dataset.ep,bt=r.querySelector(".bt"),bs=[...bt.querySelectorAll(":scope>button:not(.d-plus-ep)")];
  const titre=(r.querySelector(".tt b")||{}).textContent||("Épisode "+e);
  const items=bs.map(b=>{const k=cleBouton(b),m=MEP[k];if(!m)return null;return {ic:m.ic,l:m.l,sous:m.s||"",fn:()=>b.click()}}).filter(Boolean);
  items.push({ic:"info",l:"Détails de l'épisode",sous:"Résumé, langues, fichier",fn:()=>{const d=r.querySelector("[data-detail]"),p=document.getElementById("det-"+e);if(d&&p&&p.hidden)d.click()}});
  const sp=$('#f-options .saisons [aria-pressed="true"]'),s=sp?+sp.dataset.saison:null;
  if(window.signalerEp&&s!=null)window.signalerEp({saison:s,episode:e,titre,ligne:r},items);   /* idees-vague2-a : « Signaler un problème » (signaler.js) */
  /* un seul menu : actions de l'épisode, puis vu / non vu (vus.js) */
  if(window.vusMenuEpisode&&s!=null&&!enfants()&&window.vusMenuEpisode(s,e,items))return;
  const f=feuille("d-ep-menu","E"+String(e).padStart(2,"0")+" · "+titre);f.classList.add("d-ep-menu");
  const c=f.querySelector(".d-feuille-c");c.innerHTML=`<div class="d-liste">${items.map((x,i)=>`<button type="button" class="d-ligne" data-i="${i}">${ico(x.ic)}<span class="d-lib">${esc(x.l)}${x.sous?`<small>${esc(x.sous)}</small>`:""}</span></button>`).join("")}</div>`;
  c.onclick=ev=>{const b=ev.target.closest("[data-i]");if(!b)return;f.close();items[+b.dataset.i].fn()};
  f.showModal();
}
document.addEventListener("click",ev=>{const p=ev.target.closest(".d-plus-ep");if(!p)return;ev.preventDefault();ev.stopPropagation();const r=p.closest(".ep[data-ep]");if(r)menuEp(r)},true);
{const fc=$("#f-corps");if(fc)new MutationObserver(()=>{clearTimeout(episodes.t);episodes.t=setTimeout(()=>{episodes();
  $$("#f-options .tel-saison").forEach(el=>{const p=el.querySelector(":scope>p.n:not(.alerte)"),h=el.querySelector(":scope>h4");
    if(p&&h&&!p.dataset.dAide&&!h.querySelector(".d-aide")&&p.textContent.length>60){const A=aide(p,p.innerHTML,"Explication : télécharger la saison");if(A){A.bulle.dataset.dAide="1";p.replaceWith(A.bulle);h.appendChild(A.bouton)}}})},80)}).observe(fc,{childList:true,subtree:true})}


/* ======================================================================================================================
   Lot D5 : télécommande
   - surfaces sans cadre, pavé sans cercle doré (OK en texte clair), intertitres en casse normale ;
   - une seule touche laiton : Lecture / pause ; Stop garde sa confirmation ; pistes audio et sous-titres en listes groupées ;
   - état « box injoignable » : un bandeau plein, sans pointillés.
   ==================================================================================================================== */
CSS.push(`
dialog>.fermer:focus:not(:focus-visible),dialog .fermer:focus:not(:focus-visible){outline:none!important;box-shadow:none!important}

#rc{background:var(--s0)!important}
@media(min-width:560px){#rc{border:0!important;border-radius:var(--r-l)!important}}
#rc .rc-haut h2{font-size:28px!important;font-weight:600!important;letter-spacing:0!important}
#rc .rc-lien{font-size:14px!important;color:var(--t2)!important}
#rc h3{font-size:16px!important;font-weight:600!important;letter-spacing:0!important;text-transform:none!important;color:var(--t1)!important;margin:8px 0 0!important}
#rc button{border:0!important}
.rc-lec{background:var(--s1)!important;border:0!important;border-radius:var(--r)!important}
.rc-rien{background:var(--s1)!important;border:0!important;border-radius:var(--r)!important;color:var(--t2)!important;font-weight:400!important}
.rc-barre{background:var(--s3)!important}.rc-barre i{background:var(--laiton-fond)!important}
.rc-temps{color:var(--t2)!important;font-size:12px!important}
#rc-pad{background:var(--s1)!important;border:0!important;box-shadow:none!important}
#rc-pad .fl{color:var(--t1)!important;opacity:.9}
#rc-ok{background:var(--s2)!important;border:0!important;color:var(--t1)!important;letter-spacing:0!important;font-size:16px}
#rc-pad.act #rc-ok{background:var(--s3)!important}
#rc-pad .astuce{color:var(--t3)!important;font-size:12px!important}
.rc-rang button,.rc-lect button,.rc-lect2 button,.rc-vol button,.rc-chips button,.rc-pistes button{background:var(--s1)!important;color:var(--t1)!important;font-weight:400!important;font-size:14px!important}
.rc-rang button{min-height:64px!important}
.rc-lect .gros{background:var(--laiton-fond)!important;color:var(--sur-laiton)!important}
.rc-lect2 button[data-c="stop"]{color:var(--bad)!important}
.rc-vol .niv{background:transparent!important;border:0!important;color:var(--t2)!important}
.rc-pistes{gap:0!important;background:var(--s1);border-radius:var(--r);overflow:hidden}
.rc-pistes button{border-radius:0!important;background:transparent!important}
.rc-pistes button+button{box-shadow:inset 0 1px 0 var(--s3)}
.rc-pistes button::before{border-color:var(--t3)!important}
.rc-pistes button[aria-checked="true"]{background:transparent!important;color:var(--t1)!important;font-weight:600!important}
.rc-pistes button[aria-checked="true"]::before{border-color:var(--laiton)!important}
.rc-ia input,.rc-texte input{border:0!important;background:var(--s2)!important}
.rc-ia button{background:var(--s2)!important}
#rc-rep{background:var(--s1)!important;border:0!important;box-shadow:inset 3px 0 0 var(--laiton)}
.rc-liste button,#rc-rep .sug button{background:transparent!important}
.rc-liste img,#rc-rep .sug img{border-radius:var(--r-s)}
`);


/* ======================================================================================================================
   Lot D6 : autres vues et états
   - Ma liste, Calendrier, Collections, Gardés, Bilan, Mes notes : même grammaire (surfaces, lignes, pas de cadres) ;
   - aide refaite en « Comment faire… » (une question = la marche à suivre et un bouton qui y mène) ;
   - états vides qui expliquent et proposent l'action suivante ; bandeau Enfants réduit à une ligne ;
   - « injoignable » : un seul bandeau.
   ==================================================================================================================== */
CSS.push(`
.st-alerte{color:var(--t1)!important;font-weight:500}
span.st-alerte{display:inline-block;font-size:12px;padding:1px 8px;border-radius:999px;background:var(--s3);color:var(--t1)}
p.st-alerte::before,div.st-alerte::before{content:"";display:inline-block;width:6px;height:6px;border-radius:50%;background:var(--laiton-fond);margin-right:8px;vertical-align:middle}

#wr-per,#mn-q,#mn-tri{min-height:44px!important}
.vu-feuille button.t,dialog button.t,.mn-ligne button.t{min-height:44px!important;display:inline-flex!important;align-items:center;flex-wrap:wrap;column-gap:.3em;text-align:left}
.mn-ligne{border:0!important}
dialog>.fermer:focus-visible,dialog .fermer:focus-visible{outline:2px solid var(--t3)!important;outline-offset:2px}

.enfants-bandeau{background:transparent!important;color:var(--t2)!important;border-radius:0!important;font-size:14px!important;font-weight:400!important;padding:4px 16px!important;margin:0!important}
#hors{background:var(--s2)!important;border:0!important;border-radius:var(--r)!important}
.grille{gap:16px 8px!important}
@media(max-width:520px){.grille{grid-template-columns:repeat(3,minmax(0,1fr))!important}}
.jour h3{background:var(--s0)!important;font-size:14px!important;font-weight:600!important;text-transform:none!important;letter-spacing:0!important;color:var(--t2)!important}
.jour h3.auj{color:var(--laiton)!important}
.evt{background:var(--s1)!important;border:0!important}
.kpi{background:var(--s1)!important;border:0!important}
.kpi b,.kpi strong{color:var(--t1)}
.wr-hero{background:var(--s1)!important;color:var(--t1)!important}
.ligne-b,.nt-ligne{border:0!important}
#vue-gardes section,#vue-bilan section{margin-top:24px}
.coll-groupes{flex-wrap:nowrap!important;overflow-x:auto;scrollbar-width:none}
.coll-groupes::-webkit-scrollbar{display:none}
.coll-intro{font-size:14px;color:var(--t2)}
.d-vide-act{display:flex;justify-content:center;margin-top:12px}
.d-vide-act button{min-width:200px;display:inline-flex;align-items:center;justify-content:center;gap:8px}
/* aide : « Comment faire… » */
#aide{background:var(--s1)!important}
#aide .aide-onglets{display:flex;gap:4px;background:var(--s2);border-radius:999px;padding:4px;margin:8px 0 16px}
#aide .aide-onglets button{flex:1;min-height:44px;border-radius:999px;background:transparent;color:var(--t2);font-size:14px;position:relative}
#aide .aide-onglets button::after{content:"";position:absolute;inset:-2px 0}
#aide .aide-onglets button[aria-pressed="true"]{background:var(--s3);color:var(--t1)}
.d-cf details{border-radius:0;margin:0}
.d-cf details+details{box-shadow:inset 0 1px 0 var(--s3)}
.d-cf summary{list-style:none;display:flex;align-items:center;gap:12px;min-height:52px;padding:8px 16px;cursor:pointer;font-weight:400}
.d-cf summary::-webkit-details-marker{display:none}
.d-cf summary svg{width:22px;height:22px;color:var(--t2);flex:none}
.d-cf summary::after{content:"";margin-left:auto;flex:none;width:8px;height:8px;border-right:2px solid var(--t3);border-bottom:2px solid var(--t3);transform:rotate(45deg)}
.d-cf details[open] summary::after{transform:rotate(-135deg)}
.d-cf ol{margin:0;padding:0 16px 12px 50px;color:var(--t2);font-size:14px;line-height:1.5}
.d-cf .d-cf-bt{padding:0 16px 16px 50px}
.d-cf .d-cf-bt button{min-height:44px;font-size:14px;padding:0 16px}
`);
/* « Comment faire… » (contenu de l'aide) : dans design_suite.js, au second paquet (28/12, premier paquet sous 165 Ko compressés) ; même code,
   avec ces fonctions de design.js : */
window.designInterne={$,ico,feuille};
/* états vides : l'action suivante */
function videsActifs(){
  const L=document.querySelector("#l-liste>.vide");
  if(L&&!L.dataset.d){L.dataset.d="1";L.insertAdjacentHTML("beforeend",`<div class="d-vide-act"><button type="button" data-d-go="rech">${ico("search")} Chercher un titre</button></div>`)}
  const R=document.querySelector("#l-recherche>.vide, #l-recherche>p");
  if(R&&/Aucun titre/.test(R.textContent)&&!R.dataset.d){R.dataset.d="1";R.insertAdjacentHTML("beforeend",`<span class="d-vide-act" style="display:block">Vérifie l'orthographe, essaie le titre original, ou demande à l'assistant ci-dessus (« le film avec … »).</span>`)}
}
document.addEventListener("click",e=>{const b=e.target.closest("[data-d-go]");if(b&&b.dataset.dGo==="rech")designRecherche.ouvrir()});
new MutationObserver(()=>{clearTimeout(videsActifs.t);videsActifs.t=setTimeout(videsActifs,150)}).observe(document.querySelector("main"),{childList:true,subtree:true});

/* ======================================================================================================================
   Lot D8 : thèmes
   - sombre (vrai noir, défaut), clair (papier légèrement chaud, laiton assombri pour le texte), automatique (réglage du système) ;
   - choix dans Plus › Réglages (liste groupée façon iOS), mémorisé sur l'appareil (localStorage « theme ») ;
   - posé avant le premier affichage par un court script en tête de page.html (pas d'éclair) ; theme-color et barre d'état accordées ;
   - jetons : --laiton = accent des TEXTES et icônes (4,5:1 vérifié) ; --laiton-fond = remplissage des boutons (texte foncé dessus) ;
   - la lecture plein écran (vidéo) et les boutons posés sur une image restent sombres dans les deux thèmes (lisibilité sur l'image).
   ==================================================================================================================== */
CSS.push(`
:root:root{--sur-t1:#15100A;--laiton-fond:#D4A54A;--laiton-fond-survol:#E2B65E;--voile:rgba(0,0,0,.72);
  --bd-ok-fond:#17492F;--bd-ok-txt:#D6F5E3;--bd-laiton-fond:#3A2F14;--bd-laiton-txt:#F3D894}
html[data-theme="clair"]:root:root{color-scheme:light;
  --s0:#F4F1EA;--s1:#FFFDF8;--s2:#EAE5DB;--s3:#DCD5C8;--t1:#1B1915;--t2:#57524A;--t3:#645E54;--laiton:#7A5710;--sur-laiton:#15100A;
  --laiton-fond:#D4A54A;--laiton-fond-survol:#C99A3E;--voile:rgba(40,32,18,.38);
  --bd-ok-fond:#DDF1E4;--bd-ok-txt:#1E5B37;--bd-laiton-fond:#F3E6C4;--bd-laiton-txt:#5C4210;
  --bg:#F4F1EA;--bg2:#F4F1EA;--card:#FFFDF8;--card2:#EAE5DB;--txt:#1B1915;--dim:#57524A;--line:#DCD5C8;
  --ok:#1E7A46;--warn:#8A5A00;--bad:#B3261E;--accent:#7A5710;--accent-txt:#FFFDF8;--info:#7A5710;
  --ombre:0 10px 30px rgba(60,45,20,.14);--sur-t1:#FFFDF8;
  --orange:#9A4A00;--violet:#5E3AA8;--b-ok:#DDF1E4;--b-info:#F3E6C4;--b-violet:#E8E0F7;--b-orange:#FBE3CF;--b-gris:#E4DED2;--b-tech:rgba(0,0,0,.66)}
/* 29/12 : en clair, --laiton est un brun de texte (#7A5710) : les actions et pastilles dorées prennent le fond doré (texte foncé, 9:1 au lieu de 2,9:1) */
html[data-theme="clair"] :is(.ge-dep-fin>button,.al-ch li.ok,.pf-bts .pf-ok-bt,.vx-act .vx-prim){background:var(--laiton-fond);color:var(--sur-laiton,#15100A);border-color:transparent}
/* modules (vus.js, notes.js, remote.js, tv.js, page.html) : couleurs écrites en dur, remises sur les jetons en clair */
html[data-theme="clair"] dialog.vu-feuille,html[data-theme="clair"] dialog#mes-notes,html[data-theme="clair"] dialog#tv,html[data-theme="clair"] dialog#aide,html[data-theme="clair"] dialog#as-dlg{background:var(--s1)!important;color:var(--t1)!important;border-color:var(--s3)!important}
html[data-theme="clair"] dialog.vu-feuille *{border-color:var(--s3)}
html[data-theme="clair"] .vu-feuille .vf-notes button[aria-pressed="true"][data-vn="aime_pas"],html[data-theme="clair"] .mn-ligne .nt-rang button[aria-pressed="true"][data-vn="aime_pas"]{color:#7A3A00}
html[data-theme="clair"] .nt-stat.garde,html[data-theme="clair"] .nt-stat.partiel{color:#1E5B37}
html[data-theme="clair"] .garde{color:#1E5B37}   /* vague3-audit : « Protégé du ménage » / « Gardé » en clair : 4,26:1 -> 6,9:1 */
html[data-theme="clair"] .nt-stat.supprime{color:#7A3A00}
html[data-theme="clair"] .nt-stat.streaming{color:var(--laiton)}
html[data-theme="clair"] .bloc .bd.tech,html[data-theme="clair"] .d-repli .bd.tech,html[data-theme="clair"] .opt .bd.tech{background:var(--s2);color:var(--t1)}
html[data-theme="clair"] .nt-rang button[aria-pressed="true"]:not([data-n="aime_pas"]),html[data-theme="clair"] .vf-notes button[aria-pressed="true"]:not([data-vn="aime_pas"]){background:var(--laiton-fond)!important;color:var(--sur-laiton)!important}
html[data-theme="clair"] .nt-rang button[aria-pressed="true"] *,html[data-theme="clair"] .vf-notes button[aria-pressed="true"] *{color:inherit!important}
html[data-theme="clair"] .bd.suivi{background:var(--b-gris);color:var(--t1)}
html[data-theme="clair"] .bd.tele{color:#1E5B37}
html[data-theme="clair"] #rc{background:var(--s0)!important;color:var(--t1)!important}
html[data-theme="clair"] #rc-pad{background:var(--s1)!important;box-shadow:0 1px 3px rgba(60,45,20,.12),0 0 0 1px rgba(60,45,20,.08)!important}
html[data-theme="clair"] #rc-ok{background:var(--s2)!important;border-color:transparent!important;color:var(--t1)!important}
html[data-theme="clair"] .rc-barre{background:var(--s3)!important}
html[data-theme="clair"] .rc-rien,html[data-theme="clair"] #rc-rep{border-color:var(--s3)!important}
html[data-theme="clair"] .rc-pistes button::before{border-color:var(--t3)!important}
html[data-theme="clair"] .tv-pastille,html[data-theme="clair"] nav.vues a,html[data-theme="clair"] nav.vues button{color:var(--t2)}
html[data-theme="clair"] body{background:var(--s0)!important;color:var(--t1)!important}
html[data-theme="clair"] ::selection{background:#D4A54A66}
/* cartes et listes : ombre légère et séparateurs au lieu du simple contraste de surface */
html[data-theme="clair"] .opt,html[data-theme="clair"] .d-liste,html[data-theme="clair"] .bloc,html[data-theme="clair"] .carte,
html[data-theme="clair"] .evt,html[data-theme="clair"] .kpi,html[data-theme="clair"] #d-une{box-shadow:0 1px 2px rgba(60,45,20,.08),0 0 0 1px rgba(60,45,20,.06)}
html[data-theme="clair"] button.ba{background:var(--t1);color:var(--s1)}
html[data-theme="clair"] button.ba:hover:not(:disabled){background:#000}
html[data-theme="clair"] .tuile .pv,html[data-theme="clair"] .pv{background-color:var(--s2)}
html[data-theme="clair"] .fermer{background:var(--s2)!important;color:var(--t1)!important}
/* boutons posés sur une image (fermer, bande-annonce, badges techniques) : restent sombres, comme sur iOS */
html[data-theme="clair"] #fiche>.fermer,html[data-theme="clair"] .fiche-haut .lire{color:#fff!important;background:rgba(0,0,0,.55)!important}
html[data-theme="clair"] .bd.tech,html[data-theme="clair"] .bd.fel,html[data-theme="clair"] .bd.bientot,html[data-theme="clair"] .bd.cinema{background:rgba(0,0,0,.66);color:#fff}
/* lecture plein écran : reste sombre */
html[data-theme="clair"] .fiche-haut.joue,html[data-theme="clair"] video{background:#000}
/* poignée des feuilles : focus posé à l'ouverture, pas de trait laiton (la poignée elle-même se colore au clavier) */
.d-poignee:focus{outline:none!important}
.d-poignee:focus-visible::before{background:var(--laiton)!important}
/* Réglages */
.d-seg{display:flex;gap:4px;background:var(--s2);border-radius:var(--r);padding:4px;margin:4px 16px 12px}
.d-seg button{flex:1;min-height:44px;background:transparent!important;color:var(--t2);font-size:14px;font-weight:600;display:inline-flex;align-items:center;justify-content:center;gap:6px}
.d-seg button[aria-checked="true"]{background:var(--s1)!important;color:var(--t1);box-shadow:0 1px 3px rgba(0,0,0,.18)}
.d-seg button svg{width:18px;height:18px}
.d-reglages .d-note{font-size:14px;color:var(--t2);padding:0 16px 12px;margin:0}
`);
document.body.insertAdjacentHTML("afterbegin",`<svg xmlns="http://www.w3.org/2000/svg" width="0" height="0" style="position:absolute" aria-hidden="true" focusable="false">
<symbol id="i-settings" viewBox="0 0 24 24"><path d="M12.22 2h-.44a2 2 0 0 0-2 2v.18a2 2 0 0 1-1 1.73l-.43.25a2 2 0 0 1-2 0l-.15-.08a2 2 0 0 0-2.73.73l-.22.38a2 2 0 0 0 .73 2.73l.15.1a2 2 0 0 1 1 1.72v.51a2 2 0 0 1-1 1.74l-.15.09a2 2 0 0 0-.73 2.73l.22.38a2 2 0 0 0 2.73.73l.15-.08a2 2 0 0 1 2 0l.43.25a2 2 0 0 1 1 1.73V20a2 2 0 0 0 2 2h.44a2 2 0 0 0 2-2v-.18a2 2 0 0 1 1-1.73l.43-.25a2 2 0 0 1 2 0l.15.08a2 2 0 0 0 2.73-.73l.22-.39a2 2 0 0 0-.73-2.73l-.15-.08a2 2 0 0 1-1-1.74v-.5a2 2 0 0 1 1-1.74l.15-.09a2 2 0 0 0 .73-2.73l-.22-.38a2 2 0 0 0-2.73-.73l-.15.08a2 2 0 0 1-2 0l-.43-.25a2 2 0 0 1-1-1.73V4a2 2 0 0 0-2-2z"/><circle cx="12" cy="12" r="3"/></symbol>
<symbol id="i-sun" viewBox="0 0 24 24"><circle cx="12" cy="12" r="4"/><path d="M12 2v2"/><path d="M12 20v2"/><path d="m4.93 4.93 1.41 1.41"/><path d="m17.66 17.66 1.41 1.41"/><path d="M2 12h2"/><path d="M20 12h2"/><path d="m6.34 17.66-1.41 1.41"/><path d="m19.07 4.93-1.41 1.41"/></symbol>
<symbol id="i-moon" viewBox="0 0 24 24"><path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/></symbol>
<symbol id="i-sun-moon" viewBox="0 0 24 24"><path d="M12 8a2.83 2.83 0 0 0 4 4 4 4 0 1 1-4-4"/><path d="M12 2v2"/><path d="M12 20v2"/><path d="m4.9 4.9 1.4 1.4"/><path d="m17.7 17.7 1.4 1.4"/><path d="M2 12h2"/><path d="M20 12h2"/><path d="m6.3 17.7-1.4 1.4"/><path d="m19.1 4.9-1.4 1.4"/></symbol>
</svg>`);
/* THEMES, STYLES et ouvrirReglages (feuille « Réglages ») : dans design_suite.js (28/12, session-moonlight) ; window.designReglages : bouchon (bouchons.js) jusqu'à son arrivée */
function themeChoisi(){try{return localStorage.getItem("theme")||"sombre"}catch(e){return "sombre"}}
const mqClair=matchMedia("(prefers-color-scheme: light)");
function appliquerTheme(){
  const v=themeChoisi(),t=v==="auto"?(mqClair.matches?"clair":"sombre"):v,d=document.documentElement;
  d.setAttribute("data-theme",t==="clair"?"clair":"sombre");d.style.colorScheme=t==="clair"?"light":"dark";d.style.background="";
  const m=document.getElementById("d-theme-color");if(m)m.content=t==="clair"?"#F4F1EA":"#000000";
  const b=document.querySelector('meta[name="apple-mobile-web-app-status-bar-style"]');if(b)b.content=t==="clair"?"default":"black-translucent";
}
mqClair.addEventListener("change",()=>{if(themeChoisi()==="auto")appliquerTheme()});
appliquerTheme();
window.designTheme={choisir:v=>{try{localStorage.setItem("theme",v)}catch(e){}appliquerTheme()},actuel:themeChoisi};
/* style-verre-session-moonlight (28/12) : Réglages › Apparence › Style : Verre (par défaut) ou Classique (l'aspect d'avant), gardé sur l'appareil (localStorage « style-ui »).
   Posé avant le premier affichage par le court script de page.html ; la feuille « Verre » (page.html, #verre-20261228) ne s'applique que sous html[data-style="verre"], jamais au profil Enfants (réglage masqué). */
function styleChoisi(){try{return localStorage.getItem("style-ui")==="classique"?"classique":"verre"}catch(e){return "verre"}}
function appliquerStyle(){const d=document.documentElement,s=styleChoisi();if(d.getAttribute("data-style")!==s)d.setAttribute("data-style",s)}
appliquerStyle();
window.designStyle={choisir:v=>{try{localStorage.setItem("style-ui",v==="classique"?"classique":"verre")}catch(e){}appliquerStyle()},actuel:styleChoisi};
/* entrée « Réglages » dans Plus (dernier groupe, avec l'aide) */
function entreeReglages(){
  if(!mp||mp.querySelector("[data-d-reglages]"))return;
  const g=[...mp.querySelectorAll(":scope>.d-liste")].pop();if(!g)return;
  const a=document.createElement("button");a.type="button";a.className="d-ligne d-chev";a.dataset.dReglages="1";
  a.innerHTML=`${ico("settings")}<span class="d-lib">Réglages<small>Apparence (clair, sombre, automatique), profils</small></span>`;
  a.addEventListener("click",()=>{fermerPlus();setTimeout(()=>window.designReglages(),60)});g.prepend(a);
}
entreeReglages();if(mp)new MutationObserver(()=>entreeReglages()).observe(mp,{childList:true});
/* entrée « Réglages » de la loupe : dans design_suite.js (28/12, session-moonlight), après la liste, même ordre */

/* ======================================================================================================================
   Lot D9 : tablette et ordinateur (même PWA, mise en page adaptative)
   Paliers : téléphone < 700 px ; tablette portrait 700-899 px (barre du bas gardée : pouces, comme iPadOS en portrait) ;
   tablette paysage et ordinateur ≥ 900 px : barre du HAUT (5 destinations seulement : une barre latérale prendrait la largeur
   des affiches ; c'est aussi la barre d'onglets du haut d'iPadOS 18 et la barre d'outils de macOS) ; ≥ 1100 px : fiche en
   deux colonnes (épisodes et options à droite), télécommande en panneau latéral ; ≥ 1440 px : contenu limité à 1600 px.
   Souris et clavier : survol, focus visible, Échap ferme (natif des <dialog>), « / » ou Cmd/Ctrl+K ouvre la recherche,
   flèches gauche/droite dans une rangée, clic droit sur une affiche = menu du titre, flèches de défilement au survol des rangées.
   ==================================================================================================================== */
CSS.push(`
/* tablette portrait : affiches un peu plus grandes, grilles à 4-5 colonnes */
@media(min-width:700px) and (max-width:899px){
  .rangee{grid-auto-columns:minmax(150px,22vw)!important}
  .grille{grid-template-columns:repeat(auto-fill,minmax(140px,1fr))!important}
  dialog.d-feuille,dialog.vu-feuille{max-width:640px!important;margin:auto auto 0!important}
  #f-corps>.fiche-in,#f-corps>.fiche-act,#f-corps>.fiche-txt{max-width:720px;margin-left:auto!important;margin-right:auto!important}
}
/* grand écran : contenu centré, grilles plus denses */
@media(min-width:900px){
  main{max-width:1600px;margin-left:auto!important;margin-right:auto!important}
  .grille{grid-template-columns:repeat(auto-fill,minmax(160px,1fr))!important}
  .d-poignee{display:none!important}
  /* fenêtres centrées au lieu des feuilles du bas */
  dialog.d-feuille,dialog.vu-feuille{border-radius:16px!important;max-height:80vh;box-shadow:var(--ombre)}
}
@media(min-width:1440px){.rangee{grid-auto-columns:176px!important}}
/* survol et focus visibles (souris, clavier) */
@media(hover:hover) and (pointer:fine){
  .tuile .vis{transition:transform var(--t),box-shadow var(--t)}
  .tuile:hover .vis{transform:translateY(-2px)}
  .tuile:hover .vis img{filter:brightness(1.06)}
}
:focus-visible{outline:2px solid var(--laiton)!important;outline-offset:2px}
.tuile .vis:focus-visible{outline-offset:3px;border-radius:var(--r)}
/* rangées : flèches au survol */
.d-rang{position:relative}
.d-fl{display:none}
@media(hover:hover) and (pointer:fine) and (min-width:700px){
  .d-fl{display:grid;place-items:center;position:absolute;top:0;bottom:44px;width:48px;min-height:0;z-index:3;border-radius:0!important;
    background:linear-gradient(to right,color-mix(in srgb,var(--s0) 85%,transparent),transparent)!important;color:var(--t1);opacity:0;transition:opacity var(--t)}
  .d-fl.d-fl-d{right:0;background:linear-gradient(to left,color-mix(in srgb,var(--s0) 85%,transparent),transparent)!important}
  .d-fl.d-fl-g{left:0}
  .d-fl svg{width:28px;height:28px}
  .d-rang:hover .d-fl:not([disabled]){opacity:1}
  .d-fl[disabled]{visibility:hidden}
  /* fleche-20261226 : rien d'interactif sous la flèche → : en fin de rangée, la dernière carte s'arrête avant la flèche (48 px + la marge de 16 px
     que la rangée déborde de son cadre) ; le défilement au clavier la laisse aussi hors de cette zone (avant : les boutons de note de « À noter »
     sous la flèche dès que la rangée dépasse l'écran) */
  html body .d-rang>.rangee{padding-right:64px!important;scroll-padding-right:64px}
}
/* fiche : fenêtre large en deux colonnes ; épisodes et options à droite */
@media(min-width:1100px){
  #fiche{width:min(1240px,94vw)!important;max-width:none!important}
  #f-corps{display:grid;grid-template-columns:minmax(340px,440px) minmax(0,1fr);grid-template-rows:auto repeat(38,min-content) 1fr;column-gap:32px;align-items:start;padding-bottom:32px}
  #f-corps>.fiche-haut{grid-column:1 / -1;grid-row:1;max-height:min(420px,42vh)}
  #f-corps>.fiche-in,#f-corps>.fiche-act{grid-column:1}
  #f-corps>.fiche-txt{display:contents}
  #f-corps>.fiche-txt>*{grid-column:1;margin-left:24px!important;margin-right:0!important}
  #f-corps>.fiche-txt>#f-options{grid-column:2;grid-row:2 / -1;margin:16px 24px 0 0!important}   /* pas de « sticky » : plus haute que la fenêtre, le bas de la colonne (boutons) restait hors d'atteinte dès que celle de gauche s'allonge */
  #f-corps>.fiche-in{padding-left:24px}
  #f-corps>.fiche-act{padding-left:24px}
  #f-corps .fiche-in img.aff,#f-corps .fiche-in .aff{display:none}
}
/* télécommande : panneau latéral à droite sur grand écran */
@media(min-width:1100px){
  dialog#rc{position:fixed!important;inset:0 0 0 auto!important;margin:0!important;width:440px!important;max-width:440px!important;height:100vh!important;max-height:100vh!important;border-radius:0!important;
    box-shadow:-12px 0 40px rgba(0,0,0,.35)}
  dialog#rc[open]{animation:d-panneau var(--t-l) ease-out}
}
@keyframes d-panneau{from{transform:translateX(24px);opacity:0}to{transform:none;opacity:1}}
@media(prefers-reduced-motion:reduce){dialog#rc[open]{animation:none}}
/* aide clavier (Plus › Réglages, et « ? ») */
.d-touches{display:grid;grid-template-columns:auto 1fr;gap:8px 16px;padding:4px 16px 16px;font-size:14px;color:var(--t2)}
.d-touches kbd{font:600 13px/1 ui-monospace,SFMono-Regular,Menlo,monospace;background:var(--s2);color:var(--t1);border-radius:6px;padding:5px 8px;justify-self:start}
`);
document.body.insertAdjacentHTML("afterbegin",`<svg xmlns="http://www.w3.org/2000/svg" width="0" height="0" style="position:absolute" aria-hidden="true" focusable="false">
<symbol id="i-keyboard-d" viewBox="0 0 24 24"><path d="M10 8h.01"/><path d="M12 12h.01"/><path d="M14 8h.01"/><path d="M16 12h.01"/><path d="M18 8h.01"/><path d="M6 8h.01"/><path d="M7 16h10"/><path d="M8 12h.01"/><rect width="20" height="16" x="2" y="4" rx="2"/></symbol>
</svg>`);
/* clavier : « / » ou Cmd/Ctrl+K = recherche ; « ? » = raccourcis */
function saisieEnCours(e){const t=e.target;return t&&(t.isContentEditable||/^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))}
document.addEventListener("keydown",e=>{
  if((e.key==="k"||e.key==="K")&&(e.metaKey||e.ctrlKey)&&!e.altKey){e.preventDefault();window.designRecherche&&window.designRecherche.ouvrir();return}
  if(saisieEnCours(e)||e.metaKey||e.ctrlKey||e.altKey)return;
  if(e.key==="/"&&!document.querySelector("dialog[open]")){e.preventDefault();window.designRecherche&&window.designRecherche.ouvrir();return}
  if(e.key==="?"&&!document.querySelector("dialog[open]")){e.preventDefault();ouvrirTouches();return}
  /* flèches dans une rangée d'affiches */
  if(e.key==="ArrowRight"||e.key==="ArrowLeft"){
    /* remise-en-etat-20261226 : rails de l'accueil (accueil.js, 25/12) : même geste que les anciennes rangées */
    const a=e.target.closest&&e.target.closest(".ac-rail .ac-c");
    if(a){const L=[...a.closest(".ac-rail").querySelectorAll(".ac-c")],n=L[L.indexOf(a)+(e.key==="ArrowRight"?1:-1)];
      if(n){e.preventDefault();n.focus({preventScroll:true});n.scrollIntoView({block:"nearest",inline:"nearest",behavior:matchMedia("(prefers-reduced-motion:reduce)").matches?"auto":"smooth"})}return}
    const v=e.target.closest&&e.target.closest(".rangee .tuile");if(!v)return;
    const L=[...v.parentElement.querySelectorAll(":scope>.tuile")],i=L.indexOf(v),n=L[i+(e.key==="ArrowRight"?1:-1)];
    if(n){e.preventDefault();const b=n.querySelector(".vis")||n;b.focus({preventScroll:true});n.scrollIntoView({block:"nearest",inline:"nearest",behavior:matchMedia("(prefers-reduced-motion:reduce)").matches?"auto":"smooth"})}
  }
});
/* feuille « Raccourcis clavier » : dans design_suite.js (28/12) ; « ? » tapé avant son arrivée l'ouvre dès qu'elle est là (bouchons.js). */
function ouvrirTouches(){return window.designTouches()}
/* entrée « Raccourcis clavier » de la loupe : dans design_suite.js (28/12, session-moonlight) */
/* rangées : flèches de défilement au survol (souris) ; la molette verticale fait défiler la rangée quand Maj est tenue (comportement du navigateur) */
function flechesRangees(){
  $$(".rangee:not([data-d-fl])").forEach(r=>{
    r.dataset.dFl="1";const w=document.createElement("div");w.className="d-rang";r.before(w);w.appendChild(r);
    const mk=(cote,ic,lab)=>{const b=document.createElement("button");b.type="button";b.className="d-fl d-fl-"+cote;b.tabIndex=-1;b.setAttribute("aria-hidden","true");b.innerHTML=ico(ic);b.title=lab;
      b.addEventListener("click",()=>r.scrollBy({left:(cote==="d"?1:-1)*r.clientWidth*.85,behavior:matchMedia("(prefers-reduced-motion:reduce)").matches?"auto":"smooth"}));w.appendChild(b);return b};
    const g=mk("g","chevron-left","Précédents"),d=mk("d","chevron-right","Suivants");
    const maj=()=>{g.disabled=r.scrollLeft<=4;d.disabled=r.scrollLeft+r.clientWidth>=r.scrollWidth-4};
    r.addEventListener("scroll",maj,{passive:true});new ResizeObserver(maj).observe(r);setTimeout(maj,300);
  });
}
flechesRangees();
{const m=document.querySelector("main");if(m)new MutationObserver(()=>{clearTimeout(flechesRangees.t);flechesRangees.t=setTimeout(flechesRangees,200)}).observe(m,{childList:true,subtree:true})}
/* clic droit sur une affiche : ouvre la fiche puis le menu du titre (vu / non vu, note, Ma liste… de vus.js) */
document.addEventListener("contextmenu",e=>{
  if(!matchMedia("(pointer:fine)").matches)return;
  /* remise-en-etat-20261226 : aussi les affiches de l'accueil (accueil.js), de la Médiathèque et du Top (le clic droit n'y faisait plus rien depuis le 25/12) ;
     « Reprendre » garde son propre menu (vus.js) */
  const t=e.target.closest(".tuile,#ac-rayons .ac-c,#s-nouveau .ac-c,.md-t,.af-t");if(!t||t.closest("#l-reprendre"))return;
  const v=t.matches("[data-a='fiche']")?t:t.querySelector(".vis[data-a='fiche']");if(!v)return;
  e.preventDefault();v.click();
  let n=0;const att=setInterval(()=>{n++;const pret=document.querySelector("#fiche[open] #f-titre");
    if(document.querySelector("dialog.vu-feuille[open]")||n>40||!document.querySelector("#fiche[open]")){clearInterval(att);return}
    if(pret&&window.vusMenuTitre&&document.querySelector("#fiche[open] #vu-ligne")&&n%3===0)window.vusMenuTitre()},150);   /* état vu pas encore lu : nouvel essai */
});

/* ======================================================================================================================
   pwa-design-20261223b : « vraiment comme un Netflix » (épuration, rythme) et nouvelles fonctions du quotidien
   Rapport : plan/PWA-DESIGN-20261223b.md ; direction : plan/design-20261222/DIRECTION.md (table des fonctions tenue à jour).
   B1 rangées : flèches jamais sur écran tactile (elles s'affichaient sous chaque rangée du téléphone et de l'iPad), sous les affiches un titre et
      UNE ligne (plus de « % pour toi »), « Bientôt » sans le repère qui répète la rangée, image qui apparaît en fondu, appui qui s'enfonce ;
   B2 « À la une » : sur iPad portrait l'image large (avant : l'affiche en 4:5 prenait tout l'écran), sur PC les deux boutons côte à côte
      et plus d'affiche en doublon dans l'image ;
   B3 fiche : actions secondaires (Ma liste, Partager…) en icône + mot sous le titre, l'action laiton reste seule en grand ; ligne « Version »
      en mots simples sous la méta (4K · Dolby Vision · Dolby Atmos · VF + VO) ;
   C1 « Pour toi » : vue à part, rangées « Parce que tu as aimé… », bouton « Pas intéressé » (annulable) sur chaque affiche ;
   C2 recherche : recherches récentes (sur cet appareil), filtres des résultats (Films, Séries, Chez toi, époque) ;
   C3 suivi d'une demande comme un colis : étapes en mots simples, raison, « Et ensuite ? » (ce qui sera retenté, et quand).
   Aucune nouvelle route côté serveur : lectures existantes (/w/pour-toi, /w/chercher, /w/vue) et écriture existante (/w/vus/masquer).
   ==================================================================================================================== */
CSS.push(`
:root:root{--sur-image:rgba(0,0,0,.62);--sur-image-txt:#F2EEE6}
/* B1 : flèches de rangée seulement à la souris (la règle « icône seule » de la page les affichait partout) */
html body .d-rang>button.d-fl{display:none}
@media(hover:hover) and (pointer:fine) and (min-width:700px){html body .d-rang>button.d-fl{display:grid}}
/* B1 : sous l'affiche, un titre et une ligne */
.rangee .tuile .r{-webkit-line-clamp:1;font-style:normal;color:var(--t3);margin-top:1px}
.rangee .tuile .m{color:var(--t3)}
#l-bientot .tuile .haut-g .bd.bientot{display:none}
.tuile .vis img{transition:opacity var(--t-l)}
.tuile .vis img.d-charge{opacity:0}
.tuile .vis{transition:transform var(--t)}
.tuile .vis:active{transform:scale(.97)}
@media(hover:hover) and (pointer:fine){.tuile:hover .vis{transform:scale(1.03)}}
@media(min-width:900px){section{margin:32px 0 8px}}
/* B2 : « À la une » */
@media(min-width:700px){#d-une .d-une-aff{display:none!important}}
@media(min-width:700px) and (max-width:899px){
  #d-une .d-une-img{aspect-ratio:16/9;max-height:58vh}
  #d-une .d-une-img img{object-position:50% 30%}
  #d-une .d-une-txt{max-width:600px}
}
@media(min-width:900px){#d-une .d-une-txt{width:min(560px,60%)}#d-une .d-une-bt{flex-wrap:nowrap}#d-une .d-une-bt button{flex:0 1 220px}}
/* B3 : fiche */
#f-corps .fiche-act{gap:4px;justify-content:flex-start;padding-top:8px!important}
#f-corps .fiche-act button:not(.prim){flex:0 0 auto;flex-direction:column;gap:4px;min-width:76px;min-height:60px;padding:6px 10px;
  background:transparent!important;font-size:12px;font-weight:600;color:var(--t1);line-height:1.2;text-align:center;white-space:normal;max-width:120px}
#f-corps .fiche-act button:not(.prim):hover:not(:disabled){background:var(--s2)!important}
#f-corps .fiche-act button:not(.prim) svg{width:24px;height:24px}
#f-corps .fiche-act button[data-a="partager"]{flex:0 0 auto;padding:6px 10px}
#f-corps .fiche-act button[data-a="partager"] .txt-p{display:inline}
.d-version{display:flex;align-items:center;gap:6px;margin:6px 0 0;font-size:14px;color:var(--t1)}
.d-version svg{width:18px;height:18px;color:var(--t2);flex:none}
.d-version .d-v-l{color:var(--t2)}
/* C1 : vue « Pour toi » */
#vue-pour-toi .d-pt-intro{margin:8px 0 0;color:var(--t2);font-size:14px;line-height:1.45;max-width:720px}
#vue-pour-toi .d-pt-intro b{color:var(--t1);font-weight:600}
#vue-pour-toi .d-pt-liens{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0 0}
#vue-pour-toi .d-pt-liens button{min-height:44px;background:var(--s2);font-size:14px;padding:0 16px;border-radius:999px;display:inline-flex;align-items:center;gap:6px}
#vue-pour-toi section>h2{display:flex;align-items:baseline;gap:8px;min-width:0}
#vue-pour-toi section>h2 .d-pt-t{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}
#vue-pour-toi .tuile{position:relative}
.d-pasint{position:absolute;top:4px;right:4px;z-index:2;width:36px!important;height:36px;min-height:36px!important;min-width:36px;padding:0!important;border-radius:999px!important;
  display:grid!important;place-items:center;background:var(--sur-image)!important;color:var(--sur-image-txt)!important}
.d-pasint::after{content:"";position:absolute;inset:-4px}
.d-pasint svg{width:18px;height:18px}
@media(hover:hover) and (pointer:fine){.d-pasint{opacity:0;transition:opacity var(--t)}#vue-pour-toi .tuile:hover .d-pasint,.d-pasint:focus-visible{opacity:1}}
#vue-pour-toi .tuile.d-sort{opacity:0;transform:scale(.92);transition:opacity var(--t-l),transform var(--t-l)}
.d-etat-v{display:flex;flex-direction:column;align-items:center;gap:12px;text-align:center;padding:48px 16px;color:var(--t2);font-size:14px;line-height:1.45}
.d-etat-v svg{width:32px;height:32px;color:var(--t3)}
.d-etat-v b{color:var(--t1);font-size:16px;font-weight:600}
.d-etat-v button{min-width:200px}
.d-sq-rang{display:grid;grid-auto-flow:column;grid-auto-columns:30vw;gap:8px;overflow:hidden;margin:12px 0 24px}
@media(min-width:700px){.d-sq-rang{grid-auto-columns:150px;gap:12px}}
.d-sq-rang .squelette{aspect-ratio:2/3;height:auto;border-radius:var(--r-s)}
.d-sq-t{height:20px;width:min(280px,60%);border-radius:6px;background:var(--s2)}
/* C2 : recherche */
#d-recentes .d-groupe-t{display:flex;align-items:center}
#d-recentes .d-groupe-t button{margin-left:auto;min-height:44px;background:transparent!important;color:var(--t2);font-size:14px;font-weight:400;padding:0 4px}
#d-recentes .d-ligne svg{color:var(--t3)}
.d-rf{display:flex;flex-wrap:nowrap;gap:8px;overflow-x:auto;margin:4px 0 12px;padding-bottom:2px;scrollbar-width:none}
.d-rf::-webkit-scrollbar{display:none}
.d-rf .puce,.d-rf select{flex:none}
.d-rf[hidden],#d-recentes[hidden]{display:none!important}
.puce[aria-pressed="true"]:hover:not(:disabled){background:var(--t1);color:var(--sur-t1)}
#l-recherche .tuile.d-rf-non{display:none}
/* C3 : suivi d'une demande */
.d-colis{list-style:none;margin:8px 0 16px;padding:0}
.d-colis li{position:relative;padding:0 0 16px 32px;min-height:24px}
.d-colis li::before{content:"";position:absolute;left:7px;top:4px;width:10px;height:10px;border-radius:50%;background:var(--s3);box-shadow:0 0 0 3px var(--s1)}
.d-colis li:not(:last-child)::after{content:"";position:absolute;left:11px;top:16px;bottom:0;width:2px;background:var(--s3)}
.d-colis li.fait::before{background:var(--ok)}.d-colis li.fait::after{background:var(--ok)}
.d-colis li.en::before{background:var(--laiton-fond);box-shadow:0 0 0 3px var(--s1),0 0 0 6px color-mix(in srgb,var(--laiton-fond) 35%,transparent)}
.d-colis li.mauvais::before{background:var(--bad)}
.d-colis .d-c-t{display:block;font-size:16px;font-weight:600;color:var(--t1);line-height:1.3}
.d-colis li.avenir .d-c-t{color:var(--t2);font-weight:400}
.d-colis .d-c-s{display:block;font-size:14px;color:var(--t2);margin-top:2px;line-height:1.4}
.d-colis li.mauvais .d-c-s{color:var(--bad)}
.d-colis li.attention .d-c-s{color:var(--laiton)}   /* Trident : fusion possible, décision attendue (doré ; --laiton = brun de texte en clair) */
.d-ensuite{background:var(--s2);border-radius:var(--r);padding:12px 14px;margin:0 0 12px}
.d-ensuite b{display:block;font-size:14px;font-weight:600;color:var(--t1);margin-bottom:2px}
.d-ensuite p{margin:0;font-size:14px;color:var(--t2);line-height:1.45}
@media(prefers-reduced-motion:reduce){.tuile .vis:active,.tuile:hover .vis{transform:none!important}#vue-pour-toi .tuile.d-sort{transform:none}}
`);
document.body.insertAdjacentHTML("afterbegin",`<svg xmlns="http://www.w3.org/2000/svg" width="0" height="0" style="position:absolute" aria-hidden="true" focusable="false">
<symbol id="i-history" viewBox="0 0 24 24"><path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/><path d="M12 7v5l4 2"/></symbol>
<symbol id="i-heart-d" viewBox="0 0 24 24"><path d="M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7Z"/></symbol>
<symbol id="i-thumbs-down-d" viewBox="0 0 24 24"><path d="M17 14V2"/><path d="M9 18.12 10 14H4.17a2 2 0 0 1-1.92-2.56l2.33-8A2 2 0 0 1 6.5 2H20a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-2.76a2 2 0 0 0-1.79 1.11L12 22a3.13 3.13 0 0 1-3-3.88Z"/></symbol>
<symbol id="i-wifi-off-d" viewBox="0 0 24 24"><path d="M12 20h.01"/><path d="M8.5 16.429a5 5 0 0 1 7 0"/><path d="M5 12.859a10 10 0 0 1 5.17-2.69"/><path d="M19 12.859a10 10 0 0 0-2.007-1.523"/><path d="M2 8.82a15 15 0 0 1 4.177-2.643"/><path d="M22 8.82a15 15 0 0 0-11.288-3.764"/><path d="m2 2 20 20"/></symbol>
<symbol id="i-film-d" viewBox="0 0 24 24"><rect width="18" height="18" x="3" y="3" rx="2"/><path d="M7 3v18"/><path d="M3 7.5h4"/><path d="M3 12h18"/><path d="M3 16.5h4"/><path d="M17 3v18"/><path d="M17 7.5h4"/><path d="M17 16.5h4"/></symbol>
</svg>`);

/* ---------- B1 : affiches : sans « % pour toi » ; images en fondu ---------- */
{const t0=window.tuile;if(typeof t0==="function")window.tuile=function(o,mode){
  /* pwa-suite-20261224 (vitrine, arbitrage du 24/12) : « % pour toi » rétabli sous les affiches, comme le 22/12 */
  return t0.call(this,o,mode)}}
try{if(typeof VIT!=="undefined"&&VIT&&VIT.maj&&typeof rendreVitrine==="function")rendreVitrine()}catch(e){}
function fondu(im){
  if(im.dataset.dF||!im.closest(".tuile .vis"))return;im.dataset.dF="1";
  if(im.complete&&im.naturalWidth)return;
  im.classList.add("d-charge");const fin=()=>im.classList.remove("d-charge");
  im.addEventListener("load",fin,{once:true});im.addEventListener("error",fin,{once:true});setTimeout(fin,4000);   /* filet : jamais d'affiche invisible */
}
$$(".tuile .vis img").forEach(fondu);
new MutationObserver(ms=>{for(const m of ms)m.addedNodes.forEach(n=>{if(n.nodeType!==1)return;if(n.tagName==="IMG")fondu(n);else n.querySelectorAll&&n.querySelectorAll(".vis img").forEach(fondu)})})
  .observe($("main")||document.body,{childList:true,subtree:true});

/* ---------- B3 : fiche : ligne « Version » en mots simples ---------- */
const MOTS_V={"DV":"Dolby Vision","DV FEL":"Dolby Vision","Dolby Vision FEL":"Dolby Vision","Dolby Vision":"Dolby Vision","Atmos":"Dolby Atmos","TrueHD":"Dolby TrueHD","DTS-X":"DTS:X"};
/* [pur] badges techniques + lignes de détail du bloc « Qualité et langue » -> {chez, texte} ou null */
function motsVersion(badges,det){
  const vus=new Set(),mots=[];
  (badges||[]).forEach(t=>{const m=MOTS_V[t]||t;if(m&&!vus.has(m)){vus.add(m);mots.push(m)}});
  if(!mots.length)return null;
  det=det||[];const chez=/médiathèque/.test(det[0]||""),lg=(det[0]||"").split(" · ")[1]||"";
  const prev=det.find(t=>/^Langue prévue/.test(t));
  const langue=lg||(prev&&!chez?prev.replace(/^Langue prévue\s*:\s*/,"")+" (prévue)":"");
  return {chez,texte:mots.slice(0,4).join(" · ")+(langue?" · "+langue:"")};
}
function ligneVersion(){
  const c=$("#f-corps"),fi=c&&c.querySelector(".fiche-in");if(!fi||!$("#f-titre")||fi.querySelector(".d-version"))return;
  const bloc=$$(".bloc",c).find(b=>{const h=b.querySelector(":scope>h4");return h&&h.textContent.trim()==="Qualité et langue"});if(!bloc)return;
  const V=motsVersion($$(".badges .bd",bloc).map(x=>(x.getAttribute("title")||x.textContent).trim()),$$(":scope>.detail",bloc).map(x=>x.textContent.trim()));
  if(!V)return;
  const p=document.createElement("p");p.className="d-version";
  p.innerHTML=`${ico("film-d")}<span><span class="d-v-l">${V.chez?"Version chez toi":"Version disponible"} : </span>${esc(V.texte)}</span>`;
  const m=$$(":scope>div>.meta",fi);(m[m.length-1]||$("#f-titre")).after(p);
}
{const fc=$("#f-corps");if(fc)new MutationObserver(()=>{clearTimeout(ligneVersion.t);ligneVersion.t=setTimeout(ligneVersion,150)}).observe(fc,{childList:true,subtree:true})}

/* ---------- écriture (même forme que vus.js : jeton anti-CSRF par en-tête) ---------- */
async function ecrire(url,corps){
  try{const r=await fetch(url,{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},body:JSON.stringify(Object.assign({profil},corps))});
    return await r.json()}catch(e){return {ok:false,message:"La station ne répond pas : rien n'a changé. Réessaie dans un instant."}}
}

/* ---------- C1 : « Pour toi » ---------- */
NOMS["pour-toi"]="Pour toi";
const vPT=document.createElement("div");vPT.className="vue";vPT.id="vue-pour-toi";vPT.hidden=true;
vPT.innerHTML=`<section class="d-pt-tete" aria-label="Tes goûts"><p class="d-pt-intro" id="d-pt-intro">D'après tes notes (J'adore, J'aime, Je n'aime pas), ce que tu as vu, Ma liste et tes demandes.</p>
  <div class="d-pt-liens" id="d-pt-liens"></div></section><div id="d-pt-corps"></div>`;
($("main")||document.body).appendChild(vPT);
const sqRangees=n=>Array.from({length:n},()=>`<section aria-hidden="true"><div class="d-sq-t"></div><div class="d-sq-rang">${'<div class="squelette"></div>'.repeat(8)}</div></section>`).join("");
let PT=null,PT_P=null,PT_T=0;const PT_NON=new Set();
async function chargerPT(force){
  const corps=$("#d-pt-corps");
  if(PT&&PT_P===profil&&!force&&Date.now()-PT_T<120000){rendrePT();return}
  if(!PT||PT_P!==profil)corps.innerHTML=sqRangees(3);
  const cleL="d-pt:"+profil;
  try{PT=await j("/w/pour-toi?profil="+profil+"&limite=40");PT_P=profil;PT_T=Date.now();PT._hors=0;stock.set(cleL,JSON.stringify({t:Date.now(),d:PT}))}
  catch(e){
    let c=null;try{c=JSON.parse(stock.get(cleL)||"null")}catch(x){}
    if(c&&c.d){PT=c.d;PT._hors=c.t;PT_P=profil}
    else{corps.innerHTML=`<div class="d-etat-v" role="status">${ico("wifi-off-d")}<b>Suggestions indisponibles</b><span>La station ne répond pas pour l'instant (pas de connexion à la maison).</span><button type="button" data-d-pt-reessayer>Réessayer</button></div>`;return}
  }
  if(vueCour==="pour-toi")rendrePT();
}
function goutsTexte(){
  const g=((PT&&PT.resume_profil&&PT.resume_profil.genres)||[]).slice(0,3).map(x=>String(x[0]||"").toLowerCase()).filter(Boolean);
  let t=g.length?`Tu aimes surtout <b>${esc(g.length>1?g.slice(0,-1).join(", ")+" et "+g[g.length-1]:g[0])}</b>.`:"";
  return t+` Choisi chaque nuit d'après tes notes (J'adore, J'aime, Je n'aime pas), ce que tu as vu et Ma liste.`;
}
function tuilePT(o,raison){
  const x=Object.assign({},o.statut||{},o,{_sec:"pourtoi",raison:raison||""});
  if(x.code==="bib"||x.code==="disponible")x.raison=raison||"";
  const h=tuile(x,"sugg");
  const k=(x.type||"")+":"+(+x.tmdb||0);
  return h.replace(/<\/article>$/,`<button type="button" class="d-pasint" data-pt-non="${esc(k)}" data-titre="${esc(x.titre||"")}" aria-label="Pas intéressé par ${esc(x.titre||"ce titre")}" title="Pas intéressé">${ico("thumbs-down-d")}</button></article>`);
}
function rangPT(titre,items,raisonDe){
  if(!items.length)return "";
  return `<section><h2><span class="d-pt-t">${esc(titre)}</span><span class="n"> ${items.length}</span></h2><div class="rangee">${items.map(o=>tuilePT(o,raisonDe?raisonDe(o):"")).join("")}</div></section>`;
}
/* [pur] rangées de « Pour toi » : une rangée par raison partagée par 3 titres ou plus (5 au plus), le reste avec sa raison sous l'affiche,
   puis les sorties à venir qui ne sont ni suivies ni déjà chez toi (celles-là sont dans « Bientôt » de l'accueil) ; titres écartés retirés */
function groupesPT(D,non){
  const ok=x=>!(non&&non.has(x.type+":"+(+x.tmdb)));
  const recos=((D&&D.recommandes)||[]).filter(ok),sorties=((D&&D.sorties)||[]).filter(x=>ok(x)&&!x.suivi&&!/^(bib|disponible|partiel|encours)$/.test((x.statut||{}).code||""));
  const G=new Map();
  recos.forEach(x=>{const r=String(x.pourquoi||"").trim();const k=/^(Parce que|Réalisé par|Avec |Saga |Tu suis)/.test(r)?r:"";if(!G.has(k))G.set(k,[]);G.get(k).push(x)});
  const out=[];let seuls=[];
  [...G.entries()].sort((a,b)=>b[1].length-a[1].length).forEach(([k,L])=>{if(k&&L.length>=3&&out.length<5)out.push({titre:k.replace(/^Saga « (.+) »$/,"Dans la saga « $1 »"),items:L,raison:false});else seuls=seuls.concat(L)});
  if(seuls.length)out.push({titre:out.length?"Encore pour toi":"Choisis pour toi",items:seuls,raison:true});
  if(sorties.length)out.push({titre:"Bientôt, d'après tes goûts",items:sorties,raison:true});
  return out;
}
function rendrePT(){
  const corps=$("#d-pt-corps");if(!corps)return;
  $("#d-pt-intro").innerHTML=PT&&PT.resume_profil?goutsTexte():"D'après tes notes (J'adore, J'aime, Je n'aime pas), ce que tu as vu, Ma liste et tes demandes.";
  $("#d-pt-liens").innerHTML=enfants()?"":`<button type="button" data-d-pt-notes>${ico("star")} Mes notes et titres écartés</button>`;
  if(!PT||!PT.maj){corps.innerHTML=`<div class="d-etat-v" role="status">${ico("loader-circle")}<b>Tes suggestions se préparent</b><span>Le premier calcul prend quelques minutes. Reviens tout à l'heure.</span><button type="button" data-d-pt-reessayer>Réessayer</button></div>`;return}
  const html=groupesPT(PT,PT_NON).map(g=>rangPT(g.titre,g.items,g.raison?o=>o.pourquoi||"":null)).join("");
  const hors=PT._hors?`<div class="d-ensuite" role="status"><b>Hors connexion</b><p>Suggestions du ${esc(new Date(PT._hors).toLocaleString("fr-FR",{day:"numeric",month:"short",hour:"2-digit",minute:"2-digit"}))} : les fiches s'ouvriront quand la station répondra.</p></div>`:"";
  corps.innerHTML=hors+(html||`<div class="d-etat-v">${ico("heart-d")}<b>Pas encore assez d'indices</b><span>Note quelques titres (J'adore, J'aime, Je n'aime pas) depuis leur fiche : les suggestions s'affinent chaque nuit.</span></div>`);
}
async function pasInteresse(b){
  const [t,m]=String(b.dataset.ptNon||"").split(":");if(!/^(movie|tv)$/.test(t)||!(+m>0))return;
  const titre=b.dataset.titre||"Ce titre",art=b.closest(".tuile");b.disabled=true;
  const r=await ecrire("/w/vus/masquer",{type:t,tmdb:+m,ou:"suggestions",titre});
  if(!r||!r.ok){b.disabled=false;msg((r&&r.message)||"Échec : rien n'a changé.","err");return}
  PT_NON.add(t+":"+(+m));
  try{if(VIT&&VIT.pour_toi){VIT.pour_toi=VIT.pour_toi.filter(x=>!(x.type===t&&+x.tmdb===+m));rendreVitrine()}}catch(e){}
  if(art){art.classList.add("d-sort");setTimeout(()=>{const s=art.closest("section"),r2=art.parentElement;art.remove();
    if(r2&&!r2.querySelector(".tuile")&&s)s.remove();else if(s){const n=s.querySelector("h2 .n");if(n)n.textContent=" "+r2.querySelectorAll(".tuile").length}},matchMedia("(prefers-reduced-motion:reduce)").matches?0:240)}
  const annuler=async()=>{const r3=await ecrire("/w/vus/masquer",{type:t,tmdb:+m,ou:"suggestions",retirer:true});
    if(r3&&r3.ok){PT_NON.delete(t+":"+(+m));rendrePT();if(typeof chargerVitrine==="function")chargerVitrine();msg("Remis dans tes suggestions.","ok")}else msg((r3&&r3.message)||"Échec : réessaie.","err")};
  if(window.annulable)window.annulable("« "+titre+" » ne te sera plus proposé.",annuler);else msg("« "+titre+" » ne te sera plus proposé.","ok");
}
document.addEventListener("click",e=>{
  const n=e.target.closest("[data-pt-non]");if(n){e.preventDefault();e.stopPropagation();pasInteresse(n);return}
  if(e.target.closest("[data-d-pt-reessayer]")){chargerPT(true).then(()=>{if(PT&&!PT.maj)msg("Toujours en préparation : reviens dans quelques minutes.")});return}   /* 29/12 : plus d'appui muet */
  if(e.target.closest("[data-d-pt-notes]")){if(window.ouvrirMesNotes)window.ouvrirMesNotes();return}
},true);
function allerPT(){history.replaceState(null,"","#pour-toi");window.montrerVue("pour-toi");scrollTo({top:0})}
{const orig=window.montrerVue;if(typeof orig==="function")window.montrerVue=function(v,depuisHash){
  if(v!=="pour-toi")return orig.apply(this,arguments);
  vueCour="pour-toi";document.body.dataset.vue="pour-toi";
  $$(".vue").forEach(el=>el.hidden=el.id!=="vue-pour-toi");
  $$("nav.vues a,#menu-plus a").forEach(a=>{if((a.dataset.v||a.dataset.mv)==="pour-toi")a.setAttribute("aria-current","page");else a.removeAttribute("aria-current")});
  const bp=$("#onglet-plus");if(bp)bp.classList.toggle("actif",!matchMedia("(min-width:900px)").matches);
  stock.set("vue","pour-toi");titreEcran();chargerPT();
}}
/* entrées : « Tout voir » de la rangée Pour toi, onglet (PC), Plus (téléphone), recherche « pour toi » */
document.addEventListener("click",e=>{const b=e.target.closest('[data-plus="pourtoi"]');if(!b)return;e.preventDefault();e.stopImmediatePropagation();allerPT()},true);
{const nav=$("nav.vues"),acc=nav&&nav.querySelector('a[data-v="accueil"]');
 if(acc){const a=document.createElement("a");a.href="#pour-toi";a.dataset.v="pour-toi";a.className="d-onglet-pt";a.innerHTML=ico("heart-d")+"Pour toi";acc.after(a);
   a.addEventListener("click",e=>{e.preventDefault();if(vueCour==="pour-toi"){scrollTo({top:0,behavior:"smooth"});return}allerPT()})}}
CSS.push(`@media(max-width:899px){nav.vues a.d-onglet-pt{display:none!important}}`);
function entreePlus(){
  const mp=$("#menu-plus");if(!mp||mp.querySelector('[data-mv="pour-toi"]'))return;
  const g=mp.querySelector(".d-liste");if(!g)return;
  const a=document.createElement("a");a.href="#pour-toi";a.dataset.mv="pour-toi";
  a.innerHTML=`${ico("heart-d")}<span>Pour toi<small>Suggestions d'après tes goûts, et pourquoi</small></span>`;
  a.addEventListener("click",e=>{e.preventDefault();allerPT()});
  g.insertBefore(a,g.firstChild);
}
setTimeout(entreePlus,50);addEventListener("load",()=>setTimeout(entreePlus,50));
/* entrée « Pour toi » de la loupe : dans design_suite.js (28/12, session-moonlight) */
/* profil changé : on recharge la vue si elle est affichée */
{let enf=enfants();new MutationObserver(()=>{const n=enfants();if(n===enf)return;enf=n;PT=null;if(vueCour==="pour-toi")chargerPT(true)}).observe(document.body,{attributes:true,attributeFilter:["class"]})}
if((location.hash||"")==="#pour-toi")window.montrerVue("pour-toi");

/* C2 (recherches récentes, filtres des résultats) : dans design_suite.js (28/12, session-moonlight) ; la recherche ouverte avant son arrivée la demande tout de suite */
if((location.hash||"")==="#chercher")setTimeout(()=>{history.replaceState(null,"","#"+(vueCour||"accueil"));ouvrirRecherche()},0);   /* raccourci d'application « Rechercher » */

/* C3 (suivi d'une demande, comme un colis : suiviColis) : dans design_suite.js (28/12, session-moonlight) ; detailDemande l'attend s'il manque */

/* ======================================================================================================================
   pwa-design-20261223b, lot F (audit produit du 23/12 : « l'écart avec Netflix est dans les fiches ») :
   F1 un seul bouton principal (laiton) par état du titre, juste sous le titre : Demander / Me prévenir / Reprendre / Lire sur la TV ;
      l'état « Demandé » ou « À venir » dit une fois, en tête ; rien à regarder ni à noter tant que le titre n'existe pas ;
   F2 série : « Reprendre S1 É3 » en tête, ouverture sur la saison en cours, épisodes juste sous les saisons ;
   F3 « Demander la série » d'un geste (une demande par saison, à la suite ; « Seulement la saison N » reste) ;
   F4 « Plus d'options » : Garder sur le disque, Choisir la version, version de la saison sur le téléphone, provenance (débrideur) ;
   F5 profil Enfants : fiche réduite (Lire sur la TV, Ma liste, résumé, épisodes) ; bandeau d'une ligne, sur l'accueil seulement ;
   F6 feuille de confirmation de la page (au lieu de la boîte du navigateur) : window.confirmerFeuille(titre, texte, bouton) -> Promise<bool> ;
   F7 recherche : « Film · 2023 » sous chaque résultat, « Chez toi » au lieu d'un poids ; message Enfants « pas dans ce profil » ;
   F8 vocabulaire : plus de noms d'outils au premier niveau ; « Télécharger » = sur ce téléphone seulement.
   Aucune route ajoutée : les boutons principaux déclenchent les boutons existants (même code, mêmes confirmations, mêmes gardes).
   ==================================================================================================================== */
CSS.push(`
#d-principal{padding:12px 16px 0;display:flex;flex-direction:column;gap:8px}
#d-principal:empty{display:none}
#d-principal .d-pr-reserve{height:52px}
#d-principal .d-pr-rg{display:flex;flex-direction:column;justify-content:center;gap:2px;min-height:52px;margin:8px 0 0;padding:10px 14px;border:1px solid transparent}
#d-principal .d-pr-rg>i{display:block;height:1.45em;font-size:16px}
#d-principal .d-pr-rg>i+i{font-size:14px}
#d-principal:has(>.rg-entree)>.d-pr-rg{display:none}
#d-principal .d-pr-bt{width:100%;min-height:52px;border-radius:var(--r);background:var(--laiton-fond)!important;color:var(--sur-laiton)!important;border:0!important;font-weight:600;font-size:16px;display:inline-flex;align-items:center;justify-content:center;gap:8px}
#d-principal .d-pr-bt:disabled{opacity:.6}
#d-principal .d-pr-sec{width:100%;min-height:48px;border-radius:var(--r);background:var(--s2)!important;color:var(--t1)!important;border:0!important;font-weight:600;display:inline-flex;align-items:center;justify-content:center;gap:8px}
#d-principal .d-pr-sous{margin:0;font-size:14px;min-height:1.45em;color:var(--t2);text-align:center}
#d-principal .d-pr-etat{margin:0;display:flex;gap:10px;align-items:flex-start;font-size:16px;line-height:1.45;color:var(--t1);background:var(--s1);border-radius:var(--r);padding:12px 14px}
#d-principal .d-pr-etat svg{flex:none;width:20px;height:20px;margin-top:1px;color:var(--laiton-txt)}
#d-principal .d-pr-etat b{font-weight:600}
#f-corps .d-masque{display:none!important}
#f-options.d-tv-sec .tv-bt.tv-lire{background:var(--s2)!important;color:var(--t1)!important}
#f-options .opt .prim:not(.d-pr-bt){background:var(--s2)!important;color:var(--t1)!important}
#d-plus-opt .d-corps>*{margin-top:8px}
#d-plus-opt .d-corps .opt{background:var(--s2)}
#d-plus-opt .opt.garde.reco,#d-plus-opt .opt.garde .prim{border-color:var(--s3)!important}
#d-plus-opt .d-prov{margin:8px 0 0;font-size:14px;color:var(--t2)}
body.enfants #f-corps #tel-film,body.enfants #f-corps .opt.tel,body.enfants #f-corps #o-reg,body.enfants #d-plus-opt,body.enfants #f-corps .vx-entree,
body.enfants #f-corps details.d-repli:not(#d-gerer),body.enfants #f-corps .d-version{display:none!important}
body.enfants:not([data-vue="accueil"]) .enfants-bandeau,body.enfants.cherche .enfants-bandeau{display:none!important}
.enfants-bandeau{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
dialog#d-conf .d-feuille-c p{margin:0 0 16px;font-size:16px;line-height:1.5;color:var(--t1);white-space:pre-line}
dialog#d-conf .d-conf-bts{display:flex;flex-direction:column;gap:8px}
dialog#d-conf .d-conf-bts button{min-height:52px;border-radius:var(--r);font-weight:600;font-size:16px;border:0}
dialog#d-conf .d-conf-ok{background:var(--laiton-fond)!important;color:var(--sur-laiton)!important}
dialog#d-conf .d-conf-ok.d-destr{background:var(--s2)!important;color:var(--danger,#E5484D)!important}
dialog#d-conf .d-feuille-c>p{white-space:pre-line}
dialog#d-conf .d-conf-non{background:var(--s2)!important;color:var(--t1)!important}
#l-recherche .tuile .m .d-chez{color:var(--laiton-txt);font-weight:600}
#l-liste>.vide,#l-recherche>.vide,#l-recherche>p.vide,.vue>.vide,.grille>.vide,.grille>p.vide{grid-column:1/-1!important;width:100%;max-width:560px;justify-self:start}
`);

/* ---------- F6 : feuille de confirmation ---------- */
function confirmerFeuille(titre,texte,bouton,destructif){
  return new Promise(res=>{
    const dl=feuille("d-conf",titre);const c=dl.querySelector(".d-feuille-c");let fini=false;
    c.innerHTML=`<p></p><div class="d-conf-bts"><button type="button" class="d-conf-ok${destructif?" d-destr":""}"></button><button type="button" class="d-conf-non">Annuler</button></div>`;
    c.querySelector("p").textContent=texte||"";c.querySelector(".d-conf-ok").textContent=bouton||"Confirmer";
    const surClose=()=>{if(dl.hasAttribute("open"))return;fin(false)};   /* 29/12 : un « close » tardif de la confirmation précédente (fermeture animée) n'annule pas celle-ci */
    const fin=v=>{if(fini)return;fini=true;dl.removeEventListener("close",surClose);if(dl.open)dl.close();res(v)};
    c.querySelector(".d-conf-ok").onclick=()=>fin(true);c.querySelector(".d-conf-non").onclick=()=>fin(false);
    dl.addEventListener("close",surClose);
    try{dl.showModal()}catch(e){window.journalAppui&&window.journalAppui("confirmation : "+(e&&e.name||e));if(!dl.hasAttribute("open")){fini=true;typeof msg==="function"&&msg("La confirmation n'a pas pu s'ouvrir : touche encore une fois.","err");res(false);return}}   /* 29/12 : jamais d'échec muet */
    setTimeout(()=>{const b=c.querySelector(".d-conf-ok");if(b)b.focus()},30);
  });
}
window.confirmerFeuille=confirmerFeuille;
/* pwa-suite-20261224 : les anciennes boîtes confirm(texte) passent par la même feuille : 1re ligne = titre, reste = texte, verbe = bouton */
window.confirmerPage=function(x){const s=String(x??"");const i=s.indexOf("\n");let t=i>0?s.slice(0,i).trim():s.trim(),txt=i>0?s.slice(i+1).trim():"";
  if(t.length>90){txt=s.trim();t="Confirmer"}const m=/^(Supprimer|Arrêter|Garder|Remettre|Revenir|Prendre|Proposer|Lire|Lancer|Fusionner)/.exec(t);
  return confirmerFeuille(t,txt,m?m[1]:"Confirmer",!!(m&&/^(Supprimer|Arrêter|Revenir)/.test(m[1])))};

/* ---------- F1 à F5 : la fiche ---------- */
const AV=/^(Pas encore sorti|Au cinéma|Surveillé)/;
const nomPropre=t=>String(t||"").replace(/\s*\((Radarr|Sonarr)\)/g,"").replace(/Radarr\/Sonarr|Radarr|Sonarr/g,"la médiathèque")
  .replace(/en cache AllDebrid|en cache/g,"en streaming").replace(/AllDebrid/g,"le service de streaming").replace(/\bdans Kodi\b/g,"sur la box").replace(/\bKodi\b/g,"la box").replace(/\bMKV\b/g,"vidéo")
  .replace(/téléchargement automatique/g,"demande automatique").replace(/télécharge chaque épisode/g,"demande chaque épisode").replace(/se télécharge tout seul/g,"est demandé tout seul");
function masquer(el,oui){if(el)el.classList.toggle("d-masque",!!oui)}
function zonePrincipale(){
  const fi=$("#f-corps .fiche-in");if(!fi)return null;
  let z=$("#d-principal");if(!z){z=document.createElement("div");z.id="d-principal";z.setAttribute("aria-label","Action principale")}
  if(fi.nextElementSibling!==z)fi.after(z);
  return z;
}
function prBouton(z,icone,lib,sous,clic,secondaire){
  const b=document.createElement("button");b.type="button";b.className=secondaire?"d-pr-sec":"d-pr-bt";b.innerHTML=ico(icone)+"<span></span>";b.querySelector("span").textContent=lib;
  b.addEventListener("click",()=>clic(b));z.appendChild(b);
  if(sous){const p=document.createElement("p");p.className="d-pr-sous";p.textContent=sous;z.appendChild(p)}
  return b;
}
function prEtat(z,icone,html){z.insertAdjacentHTML("beforeend",`<p class="d-pr-etat" role="status">${ico(icone)}<span>${html}</span></p>`)}
const ee2=n=>String(n);
let SAUT_SAISON="";
/* parcours-20261227 : dès que quelqu'un choisit une saison, plus de saut automatique vers celle à reprendre (une fiche ouverte directement sur la bonne saison annulait le premier choix) */
document.addEventListener("click",e=>{if(!e.target.closest("#fiche [data-saison],#fiche [data-pg-s],#fiche [data-se-eps]"))return;const O=window.optFiche&&window.optFiche();if(O&&O.o)SAUT_SAISON=window.ficheN+":"+O.o.tmdb},true);
async function demanderSerie(o,d,b){
  const S=(d.saisons||[]).filter(s=>s.n>0&&!(s.fichiers>=s.episodes&&s.episodes));
  if(!S.length){msg("Aucune saison à demander pour ce titre.","err");return}   /* 29/12 : plus d'appui muet */
  const nom=o.titre||d.titre||"";
  if(!await confirmerFeuille("Demander la série",`« ${nom} » : ${S.length} saison${S.length>1?"s":""} ajoutée${S.length>1?"s":""} à la médiathèque de la maison.${d.langue_prevue?"\nLangue prévue : "+d.langue_prevue:""}`,"Demander la série"))return;
  b.disabled=true;let ok=0,dern="";const faites=[];
  for(const s of S){
    b.querySelector("span").textContent=`Demande de la saison ${s.n}…`;
    try{const r=await fetch("/w/action",{method:"POST",credentials:"same-origin",headers:{"Content-Type":"application/json","X-Requested-With":"demandes"},
      body:JSON.stringify({profil,action:"telecharger",type:"tv",tmdb:+o.tmdb,saison:s.n})});const x=await r.json();if(x.ok){ok++;faites.push(s.n)}else dern=x.message||"";
      if(x.refuse)break}catch(e){dern="service injoignable";break}
  }
  msg(ok?`${ok} saison${ok>1?"s":""} demandée${ok>1?"s":""} : suivi dans Plus › Demandes.`:(dern||"Demande impossible pour l'instant."));
  b.querySelector("span").textContent=ok?"Série demandée":"Demander la série";if(!ok)b.disabled=false;   /* 29/12 : rien demandé -> le bouton se réarme */
  try{chargerVue()}catch(e){}
  if(ok&&window.progressionDemande)window.progressionDemande(o,faites);   /* 26/12 : « Demandé › Recherche des épisodes… » tout de suite (progression.js) */
  if(ok&&window.blocOptions)setTimeout(()=>window.blocOptions(o,d.saison),2500);
}
/* pwa-suite-20261224 : « Plus d'options » est rangé DANS #f-options (en dernier) : quand un module redessine le bloc, le repli part avec lui et
   ses éléments sont recréés (plus de bloc périmé ni de doublon) ; tv.js et mobile.js retrouvent leurs boutons (descendants de #f-options).
   Le résumé dit ce qu'il contient (« Streaming, TV, version… »). */
const RES_PO=[["#o-reg","streaming"],[".tv-bt.tv-lire","TV"],["#tel-film:not(.d-masque)","téléphone"],["#o-garder:not([data-e=\"sur_place\"])","garder"],["#o-garder[data-e=\"sur_place\"]","déjà sur le disque"],["#tel-saison","saison sur le téléphone"],[".vx-entree","version"],[".d-ref","qualité"],[".d-prov","provenance"]];
/* 30/12 (session-page) : un redessin de #f-options (série : passage à la saison en cours ~1,5 s après l'ouverture) recréait le repli FERMÉ
   sous le doigt : « Garder la saison » ou « Choisir la version » partaient, le toucher tombait sur « Ta note ». L'état ouvert est gardé pour la
   même fiche (window.ficheN + titre TMDb : #f-titre peut porter l'ancien titre ; la fiche entière peut être reconstruite) et rendu au repli recréé. */
const cleFichePO=()=>{const O=window.optFiche&&window.optFiche();return window.ficheN+":"+(O&&O.o?O.o.type+":"+O.o.tmdb:"")};
let PO_OUV={cle:"",ouvert:false};
{const f=document.getElementById("fiche");if(f)f.addEventListener("close",()=>{PO_OUV={cle:"",ouvert:false}})}
/* le redessin peut retirer le repli avant que « toggle » (asynchrone) parte : l'état voulu est noté dès le clic sur le résumé */
document.addEventListener("click",e=>{const sm=e.target.closest&&e.target.closest("#d-plus-opt>summary");if(!sm)return;const d=sm.parentElement;
  PO_OUV={cle:cleFichePO(),ouvert:!d.open}},true);
function plusOptions(el,items,prov){
  const txt=$("#f-corps .fiche-txt");if(!txt)return;
  let p=$("#d-plus-opt");
  const vrais=items.filter(Boolean);
  /* 02/01/2027 : titre présent chez toi : le repli reste, même sans autre option, pour « Langue et sous-titres » (pistes_titre.js y pose sa ligne) */
  const PT=window.pistesTitre,OP=window.optFiche&&window.optFiche();
  if(!vrais.length&&!prov&&!(!enfants()&&PT&&PT.pistesDe(OP))){if(p)p.remove();return}
  if(!p){p=document.createElement("details");p.className="d-repli";p.id="d-plus-opt";
    p.innerHTML=`<summary><span>Plus d'options</span><span class="d-res"></span></summary><div class="d-corps"></div>`;
    if(PO_OUV.ouvert&&PO_OUV.cle===cleFichePO())p.open=true;
    p.addEventListener("toggle",()=>{if(p.isConnected)PO_OUV={cle:cleFichePO(),ouvert:p.open}})}
  if(p.parentNode!==el)el.appendChild(p);
  const c=p.querySelector(".d-corps");
  vrais.forEach((x,i)=>{if(c.children[i]!==x)c.insertBefore(x,c.children[i]||null)});
  let pv=c.querySelector(".d-prov");
  if(prov){if(!pv){pv=document.createElement("p");pv.className="d-prov";c.appendChild(pv)}if(pv.textContent!==prov)pv.textContent=prov}else if(pv)pv.remove();
  const res=RES_PO.filter(([q])=>c.querySelector(q)).map(x=>x[1]).slice(0,3).join(", ");
  const r=p.querySelector(".d-res"),t=res?res[0].toUpperCase()+res.slice(1):"";if(r.textContent!==t)r.textContent=t;
}
/* [pur] qualité d'une version (« 2160p DV · DD · 7,3 Go ») et langue prévue (« VO + sous-titres FR ») -> une phrase simple
   (« En 4K Dolby Vision, VO sous-titrée en français ») ; secours : la ligne « Version disponible » (« 4K · Dolby Vision · VO + VF »). */
function phraseVersion(qualite,langue,secours){
  const q=String(qualite||""),parts=[];
  if(/2160p|\b4K\b|UHD/i.test(q))parts.push("4K");else if(/1080p/.test(q))parts.push("HD");else if(/720p/.test(q))parts.push("HD 720p");
  if(/\bDV\b|Dolby Vision/i.test(q))parts.push("Dolby Vision");else if(/HDR10\+/i.test(q))parts.push("HDR10+");else if(/HDR/i.test(q))parts.push("HDR");
  if(!parts.length&&secours)String(secours).split(" · ").forEach(x=>{const t=x.trim();if(/^(4K|HD|Dolby Vision|HDR10\+?|HDR)$/.test(t)&&!parts.includes(t))parts.push(t)});
  const l=String(langue||"").trim();
  const lg=/^VO \+ sous-titres FR/i.test(l)?"VO sous-titrée en français":/^Japonais \+ sous-titres FR/i.test(l)?"en japonais sous-titré en français":
    /^MULTi/i.test(l)?"en français ou en VO":/^VF\b/i.test(l)?"en français":/^VO\b/i.test(l)?"en VO":l;
  if(!parts.length)return lg?lg[0].toUpperCase()+lg.slice(1):"";
  return "En "+parts.join(" ")+(lg?", "+lg:"");
}
/* L1-fiche-film (27/12, v3 du 28/12) : place du bouton principal gardée dès l'ouverture, seulement quand un bouton est presque sûr : film chez toi
   (« Lire sur la TV ») ou disponible (« Demander », hors profil Enfants et hors demande en cours). Ailleurs (séries, films sans action) rien n'est posé.
   v3 : la place a la hauteur de ce qui la remplace : un bouton fantôme (52 px), l'écart, puis une ligne du dessous vide de même métrique (p.d-pr-sous,
   une ligne de 14 px) ; pour un film chez toi hors Enfants, aussi la place de « Versions et qualité » (regarder.js, posée avec les options : le
   fantôme .d-pr-rg s'efface par CSS dès que la vraie entrée est là, sans écriture). Rien n'est posé hors ligne. La place est retirée quand on sait
   que rien ne viendra (titre refusé, /w/options en échec : ficheSansOptions). Une écriture à la pose, une au remplacement ; aucune minuterie. */
/* v4 : une fois la place retirée (options refusées ou en échec), elle n'est plus reposée pour cette fiche (PR_NON, par fiche ouverte et titre) :
   sinon le retrait, qui est une mutation, relançait ficheEssentiel par ficheReplis (60 ms) et la place revenait (boucle d'écritures ou place vide à demeure) */
let PR_NON="";
const ficheCarte=()=>{const b=$("#f-corps .fiche-act [data-k]");return b&&typeof CARTES!=="undefined"?CARTES.get(b.dataset.k)||null:null};
const ficheRef=F=>window.ficheN+":"+(F&&F.tmdb||"");
function reservePrincipale(O){
  if(!$("#fiche").open||!$("#f-titre")||$("#d-principal")||typeof navigator!=="undefined"&&navigator.onLine===false||O&&O.d&&O.d.refuse)return;
  const F=ficheCarte();
  if(!F||PR_NON===ficheRef(F)||F.type!=="movie"||!(F.code==="bib"||F.code==="dispo"&&!enfants()&&!$("#f-corps .fiche-in .bd.encours")))return;
  const z=zonePrincipale();if(!z)return;
  z.innerHTML='<div class="d-pr-reserve" aria-hidden="true"></div><p class="d-pr-sous" aria-hidden="true"></p>'+(F.code==="bib"&&!enfants()?'<div class="d-pr-rg" aria-hidden="true"><i></i><i></i></div>':"");
}
/* L1 v3 : options en échec (hors ligne, serveur muet) : rien ne remplacera la place gardée, elle est retirée (options.js) */
window.ficheSansOptions=()=>{PR_NON=ficheRef(ficheCarte());const z=$("#d-principal");if(z&&z.querySelector(":scope>.d-pr-reserve"))z.remove()};
/* L1-fiche-film (27/12, v3 du 28/12) : film chez toi lu sur la TV : « Reprendre sur la TV » dès que la box a un point de reprise pour ce film
   dans sa bibliothèque (reprise_tele, vus.py : c'est le seul cas où tv.py ouvre avec resume), même si la station le dit vu ; le temps qui reste
   est celui de la box (reste_tele), sinon aucune heure. « Revoir sur la TV » si déjà vu et sans point de reprise ; sinon « Lire sur la TV » (en
   cours d'après la station seulement : la box repart du début, l'heure se calcule sur la durée entière) ; dessous, le temps qui reste et l'heure
   de fin, calculée une fois par fiche (aucune minuterie).
   Profil Enfants (état vu non lu) : seulement « Se termine après 20 h » quand des heures de télé sont réglées et que le film les dépasse. */
let FIN_K="",FIN_T="",PR_FTV="";
const heureTxt=ms=>{const x=new Date(ms),m=x.getMinutes();return x.getHours()+" h"+(m?" "+String(m).padStart(2,"0"):"")};
const dureeTxt=n=>n<60?n+" min":Math.floor(n/60)+" h "+String(n%60).padStart(2,"0");
function finPlageEnfants(){try{const V=JSON.parse(localStorage.getItem("he-etat")||"null"),p=V&&V.plage;return p&&p.actif&&/^\d\d:\d\d$/.test(p.fin||"")?p.fin:""}catch(e){return ""}}
function filmTV(o,FI,enf){
  const f=!enf&&FI&&FI.o&&FI.o.type==="movie"&&+FI.o.tmdb===+o.tmdb&&FI.d&&FI.d.connu&&FI.d.film&&!FI.d.film.attente?FI.d.film:null;
  const rep=!!f&&f.reprise_tele===true,rb=rep?Math.round(+f.reste_tele||(f.etat==="encours"?+f.reste_min:0)||0):0,enc=rep&&rb>0,vu=!!f&&f.etat==="vu"&&!rep;
  const reste=rep?rb:+o.duree>0?Math.round(+o.duree):0,pf=enf?finPlageEnfants():"";
  let fin="";
  if(reste&&(f||pf)){
    const k=window.ficheN+":"+o.tmdb+":"+(enc?"e":"")+reste+":"+pf;
    if(FIN_K!==k){const t=Date.now()+reste*60000;FIN_K=k;FIN_T="";
      if(!enf)FIN_T="fini vers "+heureTxt(t);
      else{const L=new Date();L.setHours(+pf.slice(0,2),+pf.slice(3),0,0);if(Date.now()<+L&&t>+L)FIN_T="se termine après "+heureTxt(+L)}}
    fin=FIN_T;
  }
  const sous=[enc?"reste "+dureeTxt(reste):"",fin].filter(Boolean).join(" · ");
  return {lib:rep?"Reprendre sur la TV":vu?"Revoir sur la TV":"Lire sur la TV",sous:sous?sous.charAt(0).toUpperCase()+sous.slice(1):""};
}
function ficheEssentiel(){
  const el=$("#f-options"),O=window.optFiche&&window.optFiche();
  reservePrincipale(O);   /* L1 v4 : jamais posée quand les options sont refusées */
  if(O&&O.d&&O.d.refuse)window.ficheSansOptions();   /* L1 : refusé, rien ne viendra (retrait au plus une fois : la place n'est plus reposée ; sans place, aucune écriture) */
  if(!el||!O||!O.d||!$("#f-titre")||O.d.refuse)return;
  const {o,d}=O,z=zonePrincipale();if(!z)return;
  const c=$("#f-corps"),fa=c.querySelector(".fiche-act"),su=z.nextElementSibling,ap=su&&su.id==="se-suite"?su:z;if(fa&&ap.nextElementSibling!==fa)ap.after(fa);   /* lot Télé (26/12) : « Épisode suivant » (serie.js) reste juste sous le bouton ; les deux scripts se renvoyaient la place sans fin */
  const FI=window.vusFiche&&window.vusFiche(),p=FI&&FI.o&&+FI.o.tmdb===+o.tmdb&&FI.d&&FI.d.serie?FI.d.serie.prochain:null;
  const T=d.telecharger||{},enf=enfants();
  /* vocabulaire, au premier niveau de la fiche */
  $$("#f-options .n, #f-options .detail, #f-options h4 small, #f-corps .fiche-txt>p, #f-corps .fiche-in .bd",c).forEach(x=>{
    if(x.children.length||x.dataset.dVoc)return;const t=x.textContent,n=nomPropre(t);if(n!==t){x.dataset.dVoc="1";x.textContent=n}});
  /* état du titre -> clé (on ne refait la zone que si elle change) */
  let cle,etat="";
  if(o.type==="movie"){
    if(T.present)cle="lire";
    else if(T.en_cours)cle=(!T.relancer||AV.test(T.message||""))?"avenir":"demande";
    else if(T.surveiller)cle="prevenir";
    else if(T.possible)cle="demander";
    else cle="rien";
  }else{
    const avec=(d.saisons||[]).some(s=>s.fichiers>0);
    if(p&&avec)cle="reprendre:"+p.s+":"+p.e+":"+(FI.d.serie.vus||0);
    else if(!avec&&!d.trident&&(d.saisons||[]).length&&((d.telecharger_saison||{}).possible||(d.episodes||[]).some(e=>e.telecharger&&e.telecharger.possible)))cle="serie";
    else cle="rien";
    if(cle==="rien"&&!avec&&(d.episodes||[]).length&&!(d.episodes||[]).some(e=>e.diffuse))cle="avenir-serie";
    if(p&&avec&&!+o.ouvre_saison&&+d.saison!==+p.s&&SAUT_SAISON!==window.ficheN+":"+o.tmdb){SAUT_SAISON=window.ficheN+":"+o.tmdb;if(window.blocOptions){window.blocOptions(o,p.s);return}}
  }
  cle+=enf?":e":"";
  /* masquages et rangement (à chaque rendu : les modules redessinent #f-options) */
  const tv=el.querySelector(".tv-bt.tv-lire"),reg=el.querySelector("#o-reg"),tel=el.querySelector("#tel-film");
  const carte=q=>{const b=el.querySelector(q);return b?b.closest(".opt"):null};
  const avenir=cle.startsWith("avenir");
  el.classList.toggle("d-tv-sec",!cle.startsWith("lire"));
  if(o.type==="movie"){
    masquer(carte('[data-o="telecharger"]:not([data-d-garde])'),cle.startsWith("demander"));
    masquer(carte('[data-o="prevenir"]'),cle.startsWith("prevenir"));
    const cEn=[...el.querySelectorAll(".opt")].find(x=>/^\s*Demandé/.test((x.querySelector("h4")||{}).textContent||""));
    masquer(cEn,(cle.split(":")[0]==="demande")||avenir);
    masquer(reg,avenir);masquer(tel,avenir);masquer(tv,avenir||(cle.startsWith("lire")));
    const am=el.querySelector('.opt [data-o="ameliorer"]');masquer(am,false);   // versions-choix-complet-20270102 : la carte « Dans ta médiathèque » garde « Chercher une meilleure qualité » (page.html cache alors la copie de « Gérer ce titre ») ; masquée au « choix 4 » du 25/12, plus aucun bouton ne restait
  }
  $$(".fiche-in .bd",c).forEach(b=>{if(/^Demand/.test(b.textContent.trim()))masquer(b,true)});
  $$(":scope>.fiche-txt>p.d-etat",c).forEach(x=>{if(/^Demand|^À venir|^Au cinéma/.test(x.textContent.trim()))masquer(x,true)});
  /* pwa-suite-20261224 : la grande carte « Ta note » seulement pour un titre chez toi (la note reste à un toucher : ligne sous le titre) */
  const pasChez=avenir||/^(demander|prevenir|demande|serie)/.test(cle);
  masquer($("#vu-ligne"),avenir);masquer($("#nt-bloc"),pasChez);masquer(el.querySelector(".vu-saison"),avenir);
  $$(".ep .tt>b",el).forEach(b=>{if(b.textContent.trim()==="TBA")b.textContent="Titre à venir"});
  /* provenance (débrideur) et cartes rares : dans « Plus d'options » */
  const st=$("#nt-statut");let prov="";
  if(st&&/streaming|AllDebrid/i.test(st.textContent)){prov="Provenance : lu en streaming à la demande (rien n'est gardé sur la station tant que tu ne choisis pas « Garder sur le disque »).";masquer(st,true)}
  else if(st&&/^\s*Demandé/.test(st.textContent))masquer(st,true);   /* l'état est dit une fois, en tête (bouton principal ou ligne « À venir ») */
  else if(st)$$("*",st).forEach(x=>{if(!x.children.length&&/Radarr|Sonarr|AllDebrid/.test(x.textContent))x.textContent=nomPropre(x.textContent)});
  const rel=(cle.split(":")[0]==="demande")?(el.querySelector('.opt [data-o="telecharger"]')||null):null;
  if(rel)rel.dataset.dGarde="1";
  const vxF=$$("#f-corps .vx-entree",c).find(x=>x.parentNode&&x.parentNode.classList&&(x.parentNode.classList.contains("fiche-txt")||!!x.parentNode.closest("#d-plus-opt")));   /* film pas encore chez toi : sinon dans « Version et pistes » ;
     decisions-20261226 : une entrée déjà rangée dans « Plus d'options » compte encore comme un élément : sinon, seule dans le repli, elle partait avec lui
     (p.remove()) puis versions.js la reposait : boucle d'écritures (film en route, essai « repos » de la progression). Déjà à sa place : aucune écriture. */
  const items=[el.querySelector("#o-garder"),vxF,$("#tel-saison"),rel];
  /* pwa-suite-20261224 (A1) : film à demander : sous le bouton doré, une phrase (« En 4K Dolby Vision, VO sous-titrée en français ») ;
     la version disponible, la pastille « Dispo » et la phrase d'état (redites) masquées ; « Regarder en streaming » et « Lire sur la TV »
     (streaming sur la box) rangés dans « Plus d'options » ; « Sur ce téléphone » (rien à y faire tant que le film n'est pas chez toi) masqué */
  if(o.type==="movie"&&cle.startsWith("demander")){
    masquer($("#f-corps .fiche-in .d-version"),true);$$(".fiche-in .bd.dispo",c).forEach(b=>masquer(b,true));
    $$(":scope>.fiche-txt>p.d-etat",c).forEach(x=>{if(/^Disponible/.test(x.textContent.trim()))masquer(x,true)});
    const telP=$("#tel-film");
    if(telP&&!telP.querySelector("[data-t],a[href],button:not(.d-aide)"))masquer(telP,true);
    items.unshift($("#o-reg"),$("#f-options .tv-bt.tv-lire"));
  }
  if(o.type==="tv"){
    const eps=el.querySelector(".bloc.eps");
    if(eps){const ref=[...eps.querySelectorAll(":scope>p.detail")].find(x=>/^Qualité de référence/.test(x.textContent));if(ref){ref.classList.add("d-ref");items.push(ref)}
      const vx=eps.querySelector(":scope>.vx-entree");if(vx&&eps.lastElementChild!==vx)eps.appendChild(vx)}   /* reste dans le bloc (versions.js le recrée sinon), sous les épisodes */
  }
  plusOptions(el,items,prov);
  /* série demandée : « Seulement la saison N » */
  const ds=el.querySelector('[data-o="telecharger-saison"]');
  if(ds&&cle.startsWith("serie")&&!ds.dataset.dSeul){ds.dataset.dSeul="1";ds.classList.remove("prim");ds.innerHTML=ds.innerHTML.replace(/Demander la saison/,"Seulement la saison")}
  /* les boutons d'origine sont relus au toucher (les modules redessinent la carte) ; leur présence fait partie de la clé */
  const vise=q=>()=>{const b=$("#f-options "+q);if(b)b.click();else (window.journalAppui&&window.journalAppui("design.js : fiche pas prête"),msg("La fiche se met à jour : touche encore une fois dans un instant.","err"))};   /* 29/12 : plus d'appui muet */
  const telB=tel&&tel.querySelector('[data-t="ici-orig"],[data-t="vlc"]');
  const VG=o.type==="movie"&&d.versions_gardees&&(d.versions_gardees.versions||[]).length?d.versions_gardees:null;   /* lot E : deux versions gardées */
  const FTV=o.type==="movie"&&cle.startsWith("lire")&&tv&&!VG?filmTV(o,FI,enf):null;   /* L1-fiche-film : libellé et ligne du dessous font partie de la clé */
  const cleB=cle+"|"+(tv?"t":"")+(telB?"p":"")+(el.querySelector('[data-o="telecharger"]')?"d":"")+(el.querySelector('[data-o="prevenir"]')?"m":"")+(VG?"|"+VG.principale+VG.versions.map(v=>v.id).join(","):""),cle2=cleB+(FTV?"|"+FTV.lib+"|"+FTV.sous:"");
  if(z.dataset.k===cle2)return;
  if(FTV&&PR_FTV===cleB&&(z.dataset.k||"").startsWith(cleB+"|")){   /* L1 v3 : l'état vu arrive après le bouton : seuls les textes changent, la ligne du dessous garde sa place */
    const b=z.querySelector(":scope>.d-pr-bt"),s=b&&b.querySelector("span"),p=b&&b.nextElementSibling;
    if(s&&p&&p.classList.contains("d-pr-sous")){z.dataset.k=cle2;if(s.textContent!==FTV.lib)s.textContent=FTV.lib;if(p.textContent!==FTV.sous)p.textContent=FTV.sous;return}
  }
  if(cle.startsWith("lire")&&!tv&&z.querySelector(":scope>.d-pr-reserve")&&(el.querySelector('[data-o="regarder"]')||/Dans ta médiathèque/.test(el.textContent)))return;   /* L1 v2 : le bouton TV (tv.js, même condition) arrive dans 120 ms : la place reste gardée */
  z.dataset.k=cle2;z.innerHTML="";PR_FTV=FTV?cleB:"";
  if(cle.startsWith("lire")){
    /* lot E : Enfants ou règle de langue VF : la version avec piste française devient le bouton principal ; l'autre passe en seconde entrée */
    const P=VG&&VG.principale?VG.versions.find(v=>v.id===VG.principale):null,vg=v=>()=>{if(window.versionGardee)window.versionGardee(o,v);else (window.journalAppui&&window.journalAppui("design.js : commande absente"),msg("Cette commande n'a pas pu se charger : recharge la page puis réessaie.","err"))};   /* 29/12 : plus d'appui muet (gardees.js au second paquet) */
    if(P){
      if(tv)prBouton(z,"tv","Lire sur la TV",P.libelle,b=>{if(window.lireTV)window.lireTV(Object.assign({},o,{version:P.id}),null,null,b)});
      else prBouton(z,"play","Regarder",P.libelle,vg(P));
      if(tv||telB)prBouton(z,"film","Meilleure version","Image et son les meilleurs ; langue selon le fichier",tv?vise(".tv-bt.tv-lire"):vise('#tel-film [data-t="ici-orig"],#tel-film [data-t="vlc"]'),true);
    }else if(FTV){prBouton(z,"tv",FTV.lib,FTV.sous,vise(".tv-bt.tv-lire"));if(!FTV.sous)z.insertAdjacentHTML("beforeend",'<p class="d-pr-sous"></p>')}   /* L1 v3 : la ligne du dessous est toujours là (vide, même hauteur) */
    else if(tv)prBouton(z,"tv","Lire sur la TV",VG?"Meilleure version":"",vise(".tv-bt.tv-lire"));
    else if(!enf&&telB)prBouton(z,"play","Regarder",VG?"Meilleure version · sur ce téléphone, fichier original":"Sur ce téléphone, fichier original",vise('#tel-film [data-t="ici-orig"],#tel-film [data-t="vlc"]'));
    if(VG)VG.versions.filter(v=>v!==P).forEach(v=>prBouton(z,"film",v.libelle,"Gardée à côté : lire cette version",vg(v),true));
    if(o.type==="movie"&&T.present&&!enf)z.insertAdjacentHTML("beforeend",'<div class="d-pr-rg" aria-hidden="true"><i></i><i></i></div>');   /* L1 v4 : place de « Versions et qualité » (regarder.js, même condition), masquée par CSS dès qu'elle est là */
  }else if(cle.startsWith("demander")){
    const x=(T.options||[])[0];
    const dv=$("#f-corps .fiche-in .d-version");
    if(el.querySelector('[data-o="telecharger"]'))prBouton(z,"plus","Demander",phraseVersion(x&&x.qualite,d.langue_prevue,dv&&dv.textContent.replace(/^.*?:\s*/,""))||"Ajouté à la médiathèque de la maison",vise('[data-o="telecharger"]'));
  }else if(cle.startsWith("prevenir")){
    prEtat(z,"calendar-days",`<b>À venir</b> · ${esc(nomPropre(T.message||"pas encore sorti"))}`);
    if(el.querySelector('[data-o="prevenir"]'))prBouton(z,"bell","Me prévenir","Demandé tout seul à sa sortie, avec une notification",vise('[data-o="prevenir"]'));
  }else if(cle.startsWith("avenir-serie")){
    const m=String(d.message||"").match(/\(([^)]*)\)/),dem=$$(".fiche-in .bd, #nt-statut",c).some(x=>/Demandé|Surveill/.test(x.textContent));
    prEtat(z,"calendar-days",`<b>À venir</b>${m?" · "+esc(m[1]):""}<br>${dem?"Chaque épisode arrivera tout seul à sa diffusion ; tu seras prévenu.":"Pas encore diffusé."}`);
  }else if(cle.startsWith("avenir")){
    prEtat(z,"calendar-days",`<b>À venir</b> · ${esc(nomPropre(String(T.message||"").replace(/^Surveillé\s*:\s*/,"")))}<br>Il arrivera tout seul ; tu seras prévenu.`);
  }else if((cle.split(":")[0]==="demande")){
    /* 26/12 : l'avancée (étape, pourcentage, temps restant) est suivie en direct par progression.js juste en dessous : ici, plus de chiffre figé */
    const vif=window.progressionApres&&/^(Téléchargement|Import|Attente|Bloqué|Client|En recherche)/.test(T.message||"");   /* 26/12 : « En recherche » aussi (ligne « Demandé › Recherche d'une version… ») */
    prEtat(z,"hourglass",vif?"<b>Demandé</b> · son arrivée est suivie en direct plus bas":`<b>Demandé</b> · ${esc(nomPropre(T.message||""))}${T.progres?` · ${+T.progres} %`:""}`);
  }else if(cle.startsWith("reprendre")){
    const s=FI.d.serie,ent=p.entame||s.vus>0;
    prBouton(z,"tv",`${ent?"Reprendre":"Lire"} S${p.s} É${p.e} sur la TV`,p.entame&&p.pct?`Épisode commencé (${p.pct} %)`:"",b=>{if(window.lireTV)window.lireTV(o,+p.s,+p.e,b)});
  }else if(cle.startsWith("serie")){
    const S=(d.saisons||[]).filter(s=>s.n>0);
    if(!enf)prBouton(z,"plus",S.length>1?`Demander la série (${S.length} saisons)`:"Demander la série",d.langue_prevue?"Langue prévue : "+d.langue_prevue:"",b=>demanderSerie(o,d,b));
  }
}
{const prev=window.ficheReplisApres;window.ficheReplisApres=function(){if(prev)prev();try{ficheEssentiel()}catch(e){}}}
window.ficheEssentiel=ficheEssentiel;   /* 26/12 (progression des demandes) : options.js redessine le bouton principal juste après « Demander » (sans attendre la relecture) */
$("#fiche")&&$("#fiche").addEventListener("close",()=>{const z=$("#d-principal");if(z){z.remove()}});

/* ---------- F5 : bandeau Enfants d'une ligne ---------- */
{const b=document.querySelector(".enfants-bandeau");if(b){b.textContent="Profil Enfants : dessins animés et films familiaux, en VF.";b.title="Suppression et changement de qualité : profil Parent"}}

/* ---------- F7 : résultats de recherche ---------- */
function rechercheLisible(){
  const L=$("#l-recherche");if(!L)return;
  $$(".tuile",L).forEach(t=>{
    const m=t.querySelector(".txt>.m");if(!m)return;
    const tl=m.querySelector(".tl");if(tl){const prev=tl.previousSibling;if(prev&&prev.nodeType===3&&/·\s*$/.test(prev.textContent))prev.textContent=prev.textContent.replace(/\s*·\s*$/,"");tl.remove()}
    if(t.dataset.dAn)return;t.dataset.dAn="1";
    const an=+t.dataset.annee||0,chez=/^(bib|disponible|partiel)$/.test(t.dataset.code||"");
    const f=m.firstChild;if(an&&f&&f.nodeType===3)f.textContent=f.textContent.replace(/^(Film|Série)/,"$1 · "+an);
    if(chez)m.insertAdjacentHTML("beforeend",` · <span class="d-chez">Chez toi</span>`);
  });
  const v=L.querySelector(":scope>p.vide");
  if(v&&enfants()&&/Aucun titre/.test(v.textContent)&&!v.dataset.dEnf){v.dataset.dEnf="1";const q=($("#q")||{}).value||"";
    v.innerHTML=`Rien pour « ${esc(q)} » dans le profil Enfants. Les autres titres sont dans le profil Parent.`}
}
{const L=$("#l-recherche");if(L)new MutationObserver(()=>{clearTimeout(rechercheLisible.t);rechercheLisible.t=setTimeout(rechercheLisible,80)}).observe(L,{childList:true,subtree:true})}

/* pwa-design-20261223b, lot F (suite) : un seul titre par écran sur téléphone et tablette (le titre est déjà en haut),
   titres d'essai hors du Bilan, « Sur cet appareil » sur tablette et ordinateur */
CSS.push(`
@media(max-width:899px){
#vue-ma-liste>section:first-child>h2,#vue-calendrier>section:first-child>h2,#vue-collections h2.d-titre-double,#vue-gardes h2.d-titre-double{position:absolute!important;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
/* pwa-design-20261223b : titre en double masqué, mais son bouton (i) « À propos » reste touchable, à droite, sur sa propre ligne */
:is(#vue-ma-liste>section:first-child>h2,#vue-calendrier>section:first-child>h2,#vue-collections h2.d-titre-double,#vue-gardes h2.d-titre-double):has(.d-aide){position:static!important;width:auto;height:auto;overflow:visible;clip:auto;white-space:normal;font-size:0;line-height:0;display:flex;justify-content:flex-end;align-items:center;gap:8px;margin:0!important;padding:0!important;min-height:0}
:is(#vue-ma-liste>section:first-child>h2,#vue-calendrier>section:first-child>h2,#vue-collections h2.d-titre-double,#vue-gardes h2.d-titre-double) .d-aide{margin:0}
}
`);
function titresDoubles(){
  ["#vue-collections","#vue-gardes"].forEach(q=>{const v=$(q);if(!v)return;const h=v.querySelector("h2");if(h&&!h.classList.contains("d-titre-double")&&/^(Collections|Gardés)/.test(h.textContent.trim()))h.classList.add("d-titre-double")});
}
const ESSAI=/\bZZ Essai[^·\n]*?(\(test[^)]*\))?/;
function bilanSansEssai(){
  const v=$("#vue-bilan");if(!v)return;
  $$("li, .ligne, .carte, tr, .d-ligne",v).forEach(x=>{if(ESSAI.test(x.textContent)&&!x.classList.contains("d-masque-essai")){x.classList.add("d-masque-essai");x.style.display="none"}});
  const w=document.createTreeWalker(v,NodeFilter.SHOW_TEXT);let n;
  while((n=w.nextNode()))if(ESSAI.test(n.textContent))n.textContent=n.textContent.replace(/\s*·?\s*ZZ Essai[^·\n]*?(\(test[^)]*\))?(\s*S\d+(?:E| · É)\d+)?/g,"").replace(/^\s*·\s*/,"");
}
{const m=$("main");if(m)new MutationObserver(()=>{clearTimeout(titresDoubles.t);titresDoubles.t=setTimeout(()=>{titresDoubles();bilanSansEssai()},120)}).observe(m,{childList:true,subtree:true})}
function appareil(){
  if(!matchMedia("(min-width:900px)").matches)return;
  $$("#f-options .opt.tel>h4").forEach(h=>{const t=[...h.childNodes].find(x=>x.nodeType===3&&/Sur ce téléphone/.test(x.textContent));if(t)t.textContent=t.textContent.replace("Sur ce téléphone","Sur cet appareil")});
}
{const prev=window.ficheReplisApres;window.ficheReplisApres=function(){if(prev)prev();try{appareil()}catch(e){}}}

/* ---------- pwa-suite-20261224 (lot 3, mouvement) : jetons, feuilles, « À la une », affiche → fiche, « réduire les animations » ---------- */
CSS.push(`
/* jetons de la revue design (plan/design-revue-20261224/REVUE.md § 3.1) ; --t et --t-l deviennent des alias */
:root:root{--m-vite:120ms;--m-base:200ms;--m-ample:320ms;--m-lent:480ms;
  --c-arrivee:cubic-bezier(.2,.8,.2,1);--c-depart:cubic-bezier(.4,0,1,1);--c-passage:cubic-bezier(.4,0,.2,1);--c-ressort:cubic-bezier(.3,1.3,.5,1);
  --t:var(--m-vite);--t-l:var(--m-base);
  --d-dur-c:var(--m-base);--d-dur:var(--m-ample);--d-dur-l:var(--m-lent);--d-ease:var(--c-arrivee);--d-ease-in:var(--c-depart);--d-ease-out:var(--c-arrivee)}
/* feuilles : montée depuis le bord bas, 320 ms */
dialog.d-feuille[open],dialog.vu-feuille[open]{animation:d-monte-bas var(--m-ample) var(--c-arrivee)}
@keyframes d-monte-bas{from{transform:translateY(100%)}to{transform:none}}
/* retour tactile (revue § 2) : l'appui répond tout de suite, le relâchement est adouci */
button,.tuile .vis,.d-ligne,nav.vues a{-webkit-tap-highlight-color:transparent;touch-action:manipulation}
button:active:not(:disabled){transform:scale(.97);transition-duration:0s}
button.prim:active:not(:disabled){transform:scale(.98)}
.tuile .vis{transition:transform var(--m-base) var(--c-arrivee)}
.tuile .vis:active{transform:scale(.96);transition-duration:0s}
.d-ligne,.rg-entree{transition:background-color var(--m-ample) var(--c-passage)}
.d-ligne:active,.rg-entree:active{background-color:var(--s3)!important;transform:none!important;transition-duration:0s}
nav.vues a svg{transition:transform var(--m-base) var(--c-ressort)}
nav.vues a:active svg{transform:scale(.86);transition-duration:0s}
/* changement d'onglet : fondu seul, 200 ms (revue § 3) */
.vue:not([hidden]){animation:m-fondu var(--m-base) var(--c-passage) both}
@keyframes m-fondu{from{opacity:0}to{opacity:1}}
/* rails : aimantation « proximity » (revue § 7) */
.rangee,.ar-rangee,.af-top{scroll-snap-type:x proximity}
/* squelettes : respiration d'opacité (revue § 9) ; replis : le contenu se fond, la hauteur n'est pas animée (§ 10 e) */
.squelette,.sq-ligne{animation:m-respire 1.4s ease-in-out infinite}
@keyframes m-respire{0%,100%{opacity:1}50%{opacity:.5}}
details.d-repli[open]>:not(summary){animation:m-fondu var(--m-base) var(--c-arrivee) both}
/* lot C (revue n° 16) : Ma liste et la note se jouent une fois, au moment du choix (classe .m-vient posée par le script, retirée à la fin) */
button.liste.m-vient svg{animation:m-coche var(--m-ample) var(--c-ressort) both}
@keyframes m-coche{from{opacity:0;transform:scale(.5) rotate(-45deg)}to{opacity:1;transform:none}}
.nt-rang button.m-vient svg{animation:m-pouls var(--m-ample) var(--c-ressort) both}
@keyframes m-pouls{0%{transform:scale(1)}45%{transform:scale(1.12)}100%{transform:scale(1)}}
/* lot C (revue n° 17, première partie) : chiffres alignés et titres équilibrés */
.meta,.d-une-m,.rg-v,.kpi b,.jauge em,.d-seg-n{font-variant-numeric:tabular-nums}
#f-titre,#d-une h2,.vide b{text-wrap:balance}
.d-aux .d-note{font-size:14px;color:var(--t2);padding:0 16px 12px;margin:0}   /* lot 5 : feuilles « Ton guide », « Pour le voyage » */
dialog.d-feuille.d-sort,dialog.vu-feuille.d-sort{transform:translateY(100%)!important;opacity:.6;transition:transform 200ms var(--d-ease-in),opacity 200ms var(--d-ease-in)!important}
dialog.d-feuille.d-sort::backdrop,dialog.vu-feuille.d-sort::backdrop{opacity:0;transition:opacity 200ms}
.d-poignee{touch-action:none}
#d-une .d-une-img{position:relative}
#d-une .d-une-img img.d-une-anc{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;pointer-events:none;animation:d-fondu var(--d-dur-l) var(--d-ease-out) forwards}
@keyframes d-fondu{from{opacity:1}to{opacity:0}}
#d-une .d-une-txt.d-entre{animation:d-txt var(--m-ample) var(--c-arrivee)}
#d-une .d-une-txt.d-entre .d-une-bt{animation:d-txt var(--m-ample) var(--c-arrivee) 60ms both}
@keyframes d-txt{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
#d-une .d-une-pts{gap:6px;margin:6px 0 0;align-items:center;max-width:320px}
#d-une .d-une-pt{flex:1 1 0;width:auto;min-width:24px;height:44px;place-items:center stretch}
#d-une .d-une-pt::after{width:100%;height:3px;border-radius:2px;transform:none!important;background:rgba(242,238,230,.3)}
#d-une .d-une-pt.vu::after{background:rgba(242,238,230,.75)}
#d-une .d-une-pt.on::after{background:linear-gradient(#F2EEE6,#F2EEE6) 0 0/0% 100% no-repeat,rgba(242,238,230,.3);animation:d-seg 9s linear forwards}
#d-une[data-arret] .d-une-pt.on::after{animation:none;background:#F2EEE6}
@keyframes d-seg{to{background-size:100% 100%,auto}}
::view-transition-group(vt-affiche){animation-duration:var(--d-dur-l);animation-timing-function:var(--d-ease)}
::view-transition-old(root),::view-transition-new(root){animation-duration:var(--d-dur)}
@media (prefers-reduced-motion: reduce){
  *,*::before,*::after{animation-duration:.01ms!important;animation-iteration-count:1!important;transition-duration:.01ms!important;scroll-behavior:auto!important}
  #d-une .d-une-pt.on::after{animation:none;background:#F2EEE6}
  button:active:not(:disabled),.tuile .vis:active,nav.vues a:active svg{transform:none!important}
  button.liste.m-vient svg,.nt-rang button.m-vient svg{animation:none}
  ::view-transition-group(*),::view-transition-old(*),::view-transition-new(*){animation:none!important}
}
`);
document.addEventListener("touchstart",()=>{},{passive:true});
new MutationObserver(l=>{for(const m of l){const b=m.target;if(m.oldValue==="true"||b.getAttribute("aria-pressed")!=="true")continue;
  if(b.matches("button.liste,.nt-rang button")&&b.isConnected){b.classList.remove("m-vient");void b.offsetWidth;b.classList.add("m-vient");setTimeout(()=>b.classList.remove("m-vient"),400)}}})
  .observe(document.body,{subtree:true,attributes:true,attributeFilter:["aria-pressed"],attributeOldValue:true});   /* lot C n° 16 : seulement au passage à « choisi » */   /* revue § 2 : sans écouteur, Safari iOS peut ne jamais montrer :active */
/* affiche → fiche : transition de vue (l'affiche touchée devient l'en-tête de la fiche) ; sans prise en charge, ou « réduire les animations » : ouverture habituelle */
{let DERN=null;
 document.addEventListener("click",e=>{const v=e.target.closest(".tuile .vis,.d-aff,.rg-cl");DERN=v?{img:v.querySelector("img"),t:Date.now()}:null},true);
 const of=window.ouvrirFiche;
 if(typeof of==="function"&&typeof document.startViewTransition==="function")window.ouvrirFiche=function(o){
   const d=DERN;DERN=null;const fi=document.getElementById("fiche");
   if(!d||!d.img||Date.now()-d.t>600||!d.img.complete||!d.img.naturalWidth||(fi&&fi.open)||matchMedia("(prefers-reduced-motion: reduce)").matches)return of.apply(this,arguments);
   let r;const self=this,a=arguments;
   try{
     d.img.style.viewTransitionName="vt-affiche";
     const t=document.startViewTransition(()=>{d.img.style.viewTransitionName="";r=of.apply(self,a);const h=document.querySelector("#f-corps .fiche-haut");if(h)h.style.viewTransitionName="vt-affiche"});
     const net=()=>{d.img.style.viewTransitionName="";const h=document.querySelector("#f-corps .fiche-haut");if(h)h.style.viewTransitionName=""};
     t.finished.then(net,net);
   }catch(x){d.img.style.viewTransitionName="";if(r===undefined)r=of.apply(self,a)}
   return r;
 };}

/* ======================================================================================================================
   pwa-suite-20261224, lot C de la revue design (plan/design-revue-20261224/REVUE.md n° 3, 10 à 13, 17, 18, 20)
   ==================================================================================================================== */
/* parcours-20261227 : une fiche ouverte depuis une autre (même saga, « Prochain à voir ») garde le chemin : le retour rend la fiche d'avant, à sa hauteur ;
   avant, il fermait tout. Glisser vers le bas ferme toujours l'ensemble. Une entrée d'historique par fiche, retirée si la fiche se ferme autrement. */
{const dl=document.getElementById("fiche"),brut=window.ficheTMDb,CH=[];let ICI=null,RENDRE=false;
 const cle=o=>o?o.type+":"+(+o.tmdb):"";
 const revenir=e=>{const i=CH.indexOf(e);if(i<0)return;CH.length=i;if(!dl.open)return;
   RENDRE=true;let p;try{p=window.ouvrirFiche(e.o)}finally{RENDRE=false}
   let fini=false;const stop=()=>{fini=true};["touchstart","wheel","keydown","pointerdown"].forEach(t=>dl.addEventListener(t,stop,{once:true,passive:true}));
   const t0=Date.now(),n=window.ficheN,suivre=()=>{if(fini||!dl.open||n!==window.ficheN)return;dl.scrollTop=e.y;if(Date.now()-t0<2500)setTimeout(suivre,100)};suivre();return p};   /* les blocs arrivent l'un après l'autre : on tient la hauteur jusqu'au premier geste */
 if(dl&&typeof brut==="function"){
   window.ficheTMDb=function(o){
     if(o&&+o.tmdb){
       if(dl.open&&ICI&&!RENDRE&&cle(o)!==cle(ICI)){const e={o:ICI,y:dl.scrollTop};e.couche={fermer:()=>revenir(e)};CH.push(e);pousser(e.couche);dl.scrollTop=0}
       ICI=o}
     return brut.apply(this,arguments)};
   dl.addEventListener("close",()=>{ICI=null;CH.splice(0).reverse().forEach(e=>retirer(e.couche))});
   dl.addEventListener("click",e=>{if(!CH.length||!e.target.closest("#fiche>.fermer")||!matchMedia("(max-width:899px)").matches)return;e.preventDefault();e.stopImmediatePropagation();history.back()},true);   /* téléphone : ce bouton s'appelle « Retour » */
 }}
/* n° 10 et 11 : teinte stable tirée du titre ; les images se fondent depuis elle (480 ms), jamais depuis un gris plat */
const teinte=t=>{let h=0;for(const c of String(t||""))h=(h*31+c.codePointAt(0))>>>0;return h%360};
window.designTeinte=teinte;

function teinter(el,t){if(el&&!el.style.getPropertyValue("--m-h")){el.style.setProperty("--m-h",teinte(t));el.dataset.mT="1"}}
{const f0=fondu;fondu=function(im){const v=im.closest&&im.closest(".tuile .vis");if(v){const tu=v.closest(".tuile");teinter(v,(tu&&(tu.querySelector("h3")||{}).textContent)||im.alt||im.src)}return f0(im)}}
$$(".tuile .vis img").forEach(im=>{const v=im.closest(".tuile .vis"),tu=v&&v.closest(".tuile");if(v)teinter(v,(tu&&(tu.querySelector("h3")||{}).textContent)||im.alt||im.src)});
/* n° 12 : places de chargement (mêmes dimensions que le contenu final) à la place des mots « Chargement… » et des roulettes */
const SQ_TXT=`<span class="m-sq t"></span><span class="m-sq l"></span><span class="m-sq l c"></span><span class="m-sq bouton"></span>`;
function places(r){
  for(const p of (r.querySelectorAll?r.querySelectorAll("p.f-charge,p.vide,p.mn-vide,p.tv-etat,p.d-note,p.rg-pied"):[])){
    if(p.dataset.mSq)continue;const t=p.textContent.trim();
    if(p.matches(".rg-pied")&&/Lecture des versions/.test(t)){p.dataset.mSq="1";p.outerHTML=`<div class="m-sq-bloc" role="status" aria-label="Lecture des versions"><span class="m-sq bouton"></span><span class="m-sq carte"></span><span class="m-sq carte"></span><span class="m-sq carte"></span></div>`;continue}
    if(t!=="Chargement…")continue;p.dataset.mSq="1";
    p.outerHTML=`<div class="m-sq-bloc" role="status" aria-label="Chargement">${p.matches(".f-charge")?SQ_TXT:`<span class="m-sq l"></span><span class="m-sq l c"></span>`}</div>`;
  }
}
new MutationObserver(ms=>{for(const m of ms)m.addedNodes.forEach(n=>{if(n.nodeType===1){if(n.matches&&n.matches("p"))places(n.parentNode||n);else places(n)}})})
  .observe(document.body,{childList:true,subtree:true});
places(document.body);
/* n° 12 : accueil sans réponse : la une ne respire plus sans fin, un état d'erreur calme la remplace */
{const e0=window.echecChargement;if(typeof e0==="function")window.echecChargement=function(){const r=e0.apply(this,arguments);
  const z=document.querySelector("#d-une .d-une-attente");if(z){const u=z.parentNode;u.innerHTML=`<div class="m-vide m-vide-une" role="status">${ico("wifi-off-d")}<b>Pas de connexion à la maison</b><p>La page se remettra à jour toute seule dès que la station répond.</p><button type="button" data-reessayer>Réessayer</button></div>`}
  return r}}
/* n° 13 : états vides soignés (icône 40 px, titre, une phrase, un bouton) */
function videSoigne(el,icone,titre,phrase,bouton){
  if(!el||el.dataset.mV===titre)return;el.dataset.mV=titre;el.dataset.d="1";el.classList.add("m-vide");
  el.innerHTML=`${ico(icone)}<b>${esc(titre)}</b>${phrase?`<p>${esc(phrase)}</p>`:""}${bouton||""}`;
}
function videsLotC(){
  videSoigne(document.querySelector("#l-liste>.vide"),"bookmark","Ta liste est vide","Ouvre la fiche d'un titre et touche « Ma liste » : il t'attendra ici.",`<button type="button" data-d-go="rech">${ico("search")} Chercher un titre</button>`);
  const R=document.querySelector("#l-recherche>p.vide");
  if(R&&/Aucun titre/.test(R.textContent)&&!R.dataset.dEnf){const t=R.dataset.mV||R.textContent.trim();
    videSoigne(R,"search",t,"Vérifie l'orthographe, essaie le titre original, ou décris le film à l'assistant (« le film avec … »).")}
  for(const p of document.querySelectorAll("p.vide.injoignable:not([data-m-v])")){const t=p.textContent.trim();videSoigne(p,"wifi-off-d","Rien à afficher pour l'instant",t)}
  const s=document.getElementById("s-recherche");if(s)s.classList.toggle("m-rien",!!document.querySelector("#l-recherche>.m-vide"));
  const sl=document.querySelector("#l-liste");if(sl&&sl.closest("section"))sl.closest("section").classList.toggle("m-rien",!!sl.querySelector(":scope>.m-vide"));
}
new MutationObserver(()=>{clearTimeout(videsLotC.t);videsLotC.t=setTimeout(videsLotC,60)}).observe(document.querySelector("main")||document.body,{childList:true,subtree:true});
{const fh=()=>{const el=document.querySelector("#f-corps .fiche-haut:not([data-m-t])");if(el){const t=document.querySelector("#f-titre, #f-corps .fiche-in h3");teinter(el,t&&t.textContent)}};
 new MutationObserver(fh).observe(document.getElementById("fiche")||document.body,{childList:true,subtree:true})}
/* correctif-sintel (27/12) : film présent : la langue MESURÉE sur le fichier (/w/fiche : langue_fichier, sous_titres_fichier) remplace « Langue prévue »
   (règle d'avant la prise) dans « Qualité et langue » ; non mesurée : dit en mots, « prévu : … ». Une écriture par ouverture de fiche (data-lf). */
function langueFichier(f){   /* [pur] -> {html, res} ou null (titre absent ou série : rien ne change) */
  if(!f||typeof f.prevu!=="string")return null;
  if(f.langue_fichier)return {html:`Langue du fichier : <strong>${esc(f.langue_fichier)}</strong>`+(f.sous_titres_fichier?`<br>Sous-titres : <strong>${esc(f.sous_titres_fichier)}</strong>`:""),
    res:[f.langue_fichier,f.sous_titres_fichier?"sous-titres français":""].filter(Boolean).join(" · ")};
  return {html:"Langue : pas encore mesurée sur ton fichier"+(f.prevu?` (prévu : ${esc(f.prevu)})`:""),res:""};
}
function poserLangueFichier(f){
  const L=langueFichier(f),c=$("#f-corps");if(!L||!c)return;
  const bloc=$$(".bloc",c).find(b=>{const h=b.querySelector(":scope>h4");return h&&h.textContent.trim()==="Qualité et langue"});if(!bloc||bloc.dataset.lf)return;
  let d=$$(":scope>.detail",bloc).find(x=>/^Langue( prévue)?\s*:/.test(x.textContent.trim()));
  if(!d){d=document.createElement("div");d.className="detail";bloc.appendChild(d)}
  bloc.dataset.lf="1";if(L.res)bloc.dataset.res=L.res;d.innerHTML=L.html;
}
{const prevLF=window.apresFiche;window.apresFiche=o=>{try{poserLangueFichier(o)}catch(e){}if(prevLF)prevLF(o)}}
window.langueFichier=langueFichier;
/* n° 18 : le repli « Version et pistes » ouvre la même feuille que la ligne « Versions et qualité » (une seule façon de voir la qualité) */
document.addEventListener("click",e=>{const sm=e.target.closest("#f-corps details.d-repli>summary");if(!sm||!/^Version et pistes/.test(sm.textContent.trim()))return;
  const b=document.querySelector("#f-corps .rg-entree");if(!b)return;e.preventDefault();e.stopPropagation();b.click()},true);
/* hors ligne : le bandeau dit la même chose que l'état d'erreur */
{const h=document.getElementById("hors");if(h)h.classList.add("m-hors")}
CSS.push(`
/* n° 10-11 */
.tuile .vis[data-m-t]{background-color:hsl(var(--m-h,40) 22% 13%)}
html[data-theme="clair"] .tuile .vis[data-m-t]{background-color:hsl(var(--m-h,40) 24% 82%)}
.tuile .vis img{transition:opacity var(--m-lent) var(--c-passage)!important}
#f-corps .fiche-haut{background-color:hsl(var(--m-h,40) 22% 13%);animation:m-fondu var(--m-lent) var(--c-passage) both}
/* n° 3 : « À la une » sur téléphone : image large recadrée 4:5 ; dégradé opaque plus tôt : le texte ne se pose jamais sur un titre ni un visage du bas */
@media(max-width:899px){
  #d-une.d-une-large .d-une-img img{object-fit:cover;object-position:50% 20%}
  #d-une .d-une-img::after{height:62%;background:linear-gradient(to bottom,transparent 0,color-mix(in srgb,var(--s0) 72%,transparent) 38%,var(--s0) 62%)}
}
/* n° 20 : grand écran : largeur maximale, rails plus riches (affiches plus grandes, une rangée de plus visible) */
@media(min-width:1200px){main{max-width:1680px;margin-inline:auto}.rangee{grid-auto-columns:196px!important;gap:16px!important}}
@media(min-width:1600px){.rangee{grid-auto-columns:216px!important}}
@media(min-width:1200px){.rangee>.tuile .txt .m,.rangee>.tuile .txt .r{-webkit-line-clamp:3}}
/* n° 12 : places de chargement et points qui respirent à la place des roulettes */
.m-sq-bloc{display:block;padding:4px 0}
.m-sq{display:block;background:var(--s2);border-radius:var(--r-s,8px);animation:m-respire 1.4s ease-in-out infinite}
.m-sq.t{height:20px;width:55%;margin:4px 0 10px}.m-sq.l{height:14px;width:90%;margin:8px 0}.m-sq.l.c{width:60%}
.m-sq.carte{height:132px;border-radius:var(--r,12px);margin:0 0 12px}.m-sq.bouton{height:48px;border-radius:var(--r,12px);margin:12px 0}
.roue,.vx-etat .roue{width:26px!important;height:8px!important;border:0!important;border-radius:0!important;flex:none;display:inline-block;vertical-align:middle;
  background:radial-gradient(circle,currentColor 3px,transparent 3.5px) 0 50%/9px 8px repeat-x!important;color:var(--t2);animation:m-respire 1.2s ease-in-out infinite!important;margin:0 8px 0 0}
.attente>.roue,.attente>div>.roue{display:block;margin:0 auto 12px!important}
svg.ic:has(use[href="#i-loader-circle"]){display:none}
p:has(>svg.ic use[href="#i-loader-circle"]),.n:has(>svg.ic use[href="#i-loader-circle"]){animation:m-respire 1.4s ease-in-out infinite}
/* n° 13 : états vides et erreurs */
.m-vide{display:flex!important;flex-direction:column;align-items:center;text-align:center;gap:8px;padding:56px 24px 32px!important;color:var(--t2);background:none!important;border:0!important}
.m-vide>svg{width:40px;height:40px;color:var(--t3);stroke-width:1.5;animation:m-monte var(--m-ample) var(--c-arrivee) both}
.m-vide>b{font-size:20px;font-weight:600;color:var(--t1);text-wrap:balance;animation:m-monte var(--m-ample) var(--c-arrivee) 40ms both}
.m-vide>p{font-size:14px;line-height:1.45;margin:0;max-width:30ch;animation:m-monte var(--m-ample) var(--c-arrivee) 80ms both}
.m-vide>button{margin-top:12px;min-height:44px;animation:m-monte var(--m-ample) var(--c-arrivee) 120ms both}
@keyframes m-monte{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
.m-vide-une{min-height:0;aspect-ratio:auto}
section.m-rien h2 .n,section.m-rien h2 .d-aide,#s-recherche.m-rien>.sous{display:none!important}
.d-etat-v svg{width:40px;height:40px}.d-etat-v b{font-size:20px}
/* n° 17 : six tailles (12, 14, 16, 20, 28, 40), deux graisses, chiffres alignés */
small{font-size:14px}
.tuile small,.tl small,.m small,.r small,nav small,.d-une-m small{font-size:12px}
h4,strong,b{font-weight:600}
.n,.bd,.tl,.meta,.d-une-m,.rg-v,.kpi b,.jauge em,.tel .n,.vg-t small,[id^="c-"]{font-variant-numeric:tabular-nums}
@media (prefers-reduced-motion: reduce){.m-vide>*{animation:m-fondu var(--m-base) linear both}.m-sq,.roue,p:has(>svg.ic use[href="#i-loader-circle"]){animation:none!important}}
`);
/* ---------- injection du style, toujours en dernier dans <head> ---------- */
const st=document.createElement("style");st.id="design-20261222";
function poser(){st.textContent=CSS.join("\n");if(document.head.lastElementChild!==st)document.head.appendChild(st);const p=document.getElementById("d-pre");if(p)p.remove()}
poser();
new MutationObserver(()=>{if(document.head.lastElementChild!==st)document.head.appendChild(st)}).observe(document.head,{childList:true});
window.designCSS=c=>{CSS.push(c);poser()};
/* 28/12 (session-moonlight) : fonctions de design.js dont se sert design_suite.js (second paquet) */
Object.assign(window.designInterne,{$$,q,panneau,nrm,raccourcis,FONCTIONS,allerPT,enfants,allerVue,allerPlus,apresRech,fermerRecherche,libelleEtat,themeChoisi,styleChoisi,uneAuto,uneSuivante,uneArret:uneArreter});   /* revue client 29/12 (n° 6) : « Fixe » passe par uneArreter (minuteur remis à null) */
})();

/* ---------- pwa-qualite-20261223 : styles (passe de non-régression du 23/12) ---------- */
if(window.designCSS)window.designCSS(`
/* une feuille ou une fiche ouverte : la page dessous ne défile plus (iPhone : le défilement « traversait » la fiche) ; PC inchangé (barre de défilement) */
dialog{overscroll-behavior:contain}
@media (pointer:coarse){html:has(dialog[open]:modal){overflow:hidden}}
/* Gardés › « Détail par saison » : zone d'appui de 44 px (23 px avant) */
.nt-saisons>summary{min-height:44px;padding:10px 0;box-sizing:border-box;cursor:pointer}
`);

/* ---------- pwa-qualite-20261223 : images à la bonne taille, même rendu ----------
   Affiches TMDb (w500, ou « original » de 2000 px dans « Sagas ») et TheTVDB (680 px) : on donne aussi les versions plus petites (TMDb w342 / w500 /
   w780, TheTVDB « _t » 340 px, annoncée 360w comme TMDb : un iPhone x3 (342 points pour 114) garde la petite) ; le navigateur prend
   la plus petite qui reste au moins aussi nette que l'écran (iPhone : toujours la grande ; PC et iPad : la petite, 2 à 5 fois plus légère). */
(()=>{
  const TMDB=/^(https:\/\/image\.tmdb\.org\/t\/p\/)(w500|original)(\/[^?#]+)$/,TVDB=/^(https:\/\/artworks\.thetvdb\.com\/banners\/.+\/posters\/[^/?#]+?)(\.jpe?g)$/i;
  function regler(im){
    const s=im.getAttribute("src")||"";if(im.dataset.pqT===s)return;
    if(im.dataset.pqT){im.removeAttribute("srcset");im.removeAttribute("sizes");delete im.dataset.pqT}   /* image changée : on repart de la nouvelle */
    let set="",m=TMDB.exec(s);
    if(m)set=m[2]==="w500"?`${m[1]}w342${m[3]} 360w, ${s} 500w`:`${m[1]}w342${m[3]} 360w, ${m[1]}w500${m[3]} 500w, ${m[1]}w780${m[3]} 780w, ${s} 2000w`;   /* revue fluidité (4) : 360w, agrandissement de 3 % invisible ; iPhone x3 garde la petite */   /* « original » (sagas : 2000 px pour 117 affichés) */
    else if((m=TVDB.exec(s))&&!/_t$/.test(m[1]))set=`${m[1]}_t${m[2]} 360w, ${s} 680w`;
    if(!set)return;
    im.dataset.pqT=s;
    const w=im.offsetWidth||(im.parentElement?im.parentElement.offsetWidth:0);   /* (16) sans getBoundingClientRect par image */
    const t=im.closest(".tuile");if(t&&t.parentElement&&[...t.parentElement.children].indexOf(t)<3&&t.closest("#vue-accueil"))im.fetchPriority="high";   /* (4) 3 premières tuiles */
    im.sizes=w>0?Math.ceil(w)+"px":"(min-width:900px) 200px, 140px";
    im.srcset=set;
    im.addEventListener("error",()=>{if(im.srcset){im.removeAttribute("srcset");im.removeAttribute("sizes")}},{once:true});   /* petite version absente : la grande */
  }
  const tout=r=>{if(r.tagName==="IMG")regler(r);else if(r.querySelectorAll)r.querySelectorAll("img").forEach(regler)};
  new MutationObserver(ms=>{for(const m of ms){if(m.type==="attributes")regler(m.target);else m.addedNodes.forEach(tout)}})
    .observe(document.body,{childList:true,subtree:true,attributes:true,attributeFilter:["src"]});
  tout(document.body);
})();
