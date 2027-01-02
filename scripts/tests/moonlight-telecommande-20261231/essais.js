/* essais.js (moonlight-telecommande-20261231) : barre de position et détail des pistes de remote.js, sur la fausse page de rien-au-repos-20261229. */
"use strict";
const path=require("path"),{creer}=require("../pwa-rien-au-repos-20261229/fausse-page.js");
const APP=path.resolve(process.argv[2]);let KO=0,OK=0;
const v=(n,c,d)=>{console.log((c?"  ok  ":"  ÉCHEC  ")+n+(c||d===undefined?"":" : "+JSON.stringify(d).slice(0,300)));c?OK++:KO++};
(async()=>{
  let pos=100,titre="Essai",duree=7200;const rc=[];
  const P=creer({reponses:{"/w/tv/riche":()=>({joignable:true,volume:{muet:false,niveau:40},lecture:{titre,titre_court:titre,position:pos+=4,duree,pause:false,qualite:[],audio_actuel:0,st_actuel:null,
    audio_pistes:[{index:0,libelle:"Français",detail:"Piste 1 · <b>VFF"},{index:1,libelle:"Anglais"}],st_pistes:[{index:0,libelle:"Français",detail:"Piste 1 · PGS"}]}}),
    "/w/tv/rc":(u,o)=>{rc.push(JSON.parse(o.body));return {ok:true}}},tous:{"#rc-lec .rc-temps span":2}});
  P.charger(APP,"remote.js");P.G.ouvrirRC();await P.avancer(8000);
  const D=P.id("rc"),po=P.id("rc-pos"),i=P.id("rc-lec").querySelector(".rc-barre").firstElementChild,larg=()=>i.style.width;
  const env=(type,x)=>D.dispatchEvent({type,target:x||po});
  v("la barre est un curseur nommé, borné à la durée",/type="range" id="rc-pos" min="0" max="7200"[^>]*aria-label="Position dans le film"/.test(P.id("rc-lec").innerHTML));
  v("le curseur suit la lecture",+po.value===pos,[po.value,pos]);
  const h=P.id("rc-pistes").innerHTML;
  v("détail des pistes affiché et échappé",h.includes("<small>Piste 1 · &lt;b&gt;VFF</small>")&&h.includes("<small>Piste 1 · PGS</small>")&&!h.includes("undefined"),h);
  po.max="7200";po.value="3600";env("input");const l=larg();await P.avancer(12000);
  v("doigt posé : la relecture ne déplace ni la barre ni le curseur",l==="50%"&&larg()==="50%"&&po.value==="3600",[l,larg(),po.value]);
  v("doigt posé : aucun ordre à la box",rc.length===0,rc);
  env("change");await P.avancer(100);
  v("au lâcher : un seul ordre, avec la durée affichée",rc.length===1&&rc[0].cmd==="aller"&&rc[0].position===3600&&rc[0].duree===7200,rc);
  await P.avancer(5000);v("puis la barre suit de nouveau le film",+po.value===pos,[po.value,pos]);
  po.value="10";env("input");env("pointercancel");await P.avancer(500);v("geste interrompu : vraie position rendue, aucun ordre",+po.value===pos&&rc.length===1,[po.value,pos]);
  po.value="10";env("input");titre="Autre film";await P.avancer(5000);v("film changé sous le doigt : la barre reprend",+po.value===pos,[po.value,pos]);
  duree=0;await P.avancer(5000);v("durée inconnue (direct) : pas de curseur",!/rc-pos"? min|id="rc-pos"/.test(P.id("rc-lec").innerHTML));
  v("aucune erreur de script",P.erreurs.length===0,P.erreurs[0]);
  console.log("js : "+OK+" ok, "+KO+" échec(s)");process.exit(KO?1:0);
})();
