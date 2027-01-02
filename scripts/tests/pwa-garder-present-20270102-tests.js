/* « Garder sur le disque » parfois absent de la fiche (retour du propriétaire, iPhone, 02/01/2027). garder.js est joué dans node avec une page réduite.
   usage : node pwa-garder-present-20270102-tests.js [dossier app] */
"use strict";
const fs=require("fs"),path=require("path"),vm=require("vm");
const APP=process.argv[2]||path.join(__dirname,"..","..","config","demandes","app");
let ok=0,ko=0;const v=(n,c,d)=>{c?ok++:ko++;console.log((c?"  ok  ":"  ÉCHEC  ")+n+(c?"":" : "+d))};
function monde(lectures){
  const T=[];let now=0,id=0,carte=null,lus=0;const ec={};
  const zone={insertAdjacentHTML:(p,h)=>{const k=/id="o-garder"/.test(h);if(k)carte={html:h,remove(){carte=null},querySelector:()=>null}}};
  const fiche={open:true,addEventListener:(t,f)=>{ec["fiche:"+t]=f}};
  const doc={hidden:false,head:{appendChild(){}},body:{classList:{contains:()=>false}},createElement:()=>({}),
    addEventListener:(t,f)=>{(ec[t]=ec[t]||[]).push(f)},querySelectorAll:()=>[],
    querySelector:q=>/\.choix|\.saisons/.test(q)?zone:null,
    getElementById:i=>i==="o-garder"?carte:i==="f-options"?{}:null};
  const win={ficheN:1,addEventListener:(t,f)=>{(ec["w:"+t]=ec["w:"+t]||[]).push(f)}};
  const ctx={window:win,document:doc,console,Date:{now:()=>now},Promise,Object,Math,String,encodeURIComponent,profil:"parent",
    esc:s=>String(s),ic:()=>"",msg(){},$:()=>fiche,
    setTimeout:(f,ms)=>{T.push({id:++id,f,t:now+(ms||0)});return id},clearTimeout:h=>{const i=T.findIndex(x=>x.id===h);if(i>=0)T.splice(i,1)},
    j:async()=>{const r=lectures[Math.min(lus,lectures.length-1)];lus++;if(r==="panne")throw new Error("réseau");return r}};
  vm.createContext(ctx);vm.runInContext(fs.readFileSync(path.join(APP,"garder.js"),"utf-8"),ctx);
  const souffle=async()=>{for(let i=0;i<20;i++)await Promise.resolve()};
  return {win,fiche,ec,get carte(){return carte},get lus(){return lus},get minuteries(){return T.length},effacer(){carte=null},souffle,
    ouvrir:async o=>{win.carteGarder({querySelector:()=>null},Object.assign({type:"movie",tmdb:42,titre:"Essai"},o),{telecharger:{fichier:{}},saison:1,episodes:[]});},
    avancer:async ms=>{const fin=now+ms;for(;;){T.sort((a,b)=>a.t-b.t);if(!T.length||T[0].t>fin)break;const x=T.shift();now=x.t;x.f();await souffle()}now=fin}};
}
const BON={ok:true,dans_mediatheque:true,eligible:true,etat:"aucun",taille_txt:"60 Go"};
(async()=>{
  let m=monde([BON]);await m.ouvrir();await m.souffle();
  v("lecture réussie : la carte est là",!!m.carte);v("lecture réussie, rien en cours : aucune relecture",m.minuteries===0&&m.lus===1,m.minuteries+" "+m.lus);
  for(const o of [{type:"movie"},{type:"tv"}]){
    m=monde(["panne",BON]);await m.ouvrir(o);await m.souffle();await m.avancer(10000);
    v("première lecture ratée ("+o.type+") : la carte arrive en moins de 10 s",!!m.carte,"lectures "+m.lus);
  }
  m=monde(["panne","panne","panne",BON]);await m.ouvrir();await m.souffle();await m.avancer(30000);
  v("trois lectures ratées de suite : la carte arrive en moins de 30 s",!!m.carte,"lectures "+m.lus);
  m=monde(["panne"]);await m.ouvrir();await m.souffle();await m.avancer(600000);
  v("panne durable : les essais s'arrêtent (entre 3 et 8 lectures en 10 min)",m.lus>=3&&m.lus<=8&&m.minuteries===0,m.lus+" lectures, "+m.minuteries+" minuterie");
  m=monde(["panne",BON]);await m.ouvrir();await m.souffle();m.win.ficheN=2;await m.avancer(60000);
  v("autre fiche ouverte entre-temps : plus aucune lecture",m.lus===1,m.lus);
  m=monde(["panne",BON]);await m.ouvrir();await m.souffle();m.ec["fiche:close"]();await m.avancer(60000);
  v("fiche fermée : plus aucune lecture",m.lus===1,m.lus);
  m=monde([BON,"panne",BON]);await m.ouvrir();await m.souffle();m.effacer();await m.ouvrir();
  v("fiche redessinée : la carte connue est remise tout de suite",!!m.carte,"absente");
  await m.souffle();v("fiche redessinée, lecture ratée : la carte reste",!!m.carte,"absente");
  m=monde([BON,{ok:true,dans_mediatheque:false}]);await m.ouvrir();await m.souffle();m.effacer();await m.ouvrir();await m.souffle();
  v("fiche redessinée, titre parti de la médiathèque : la carte se retire",!m.carte,"présente");
  m=monde([BON,"panne"]);await m.ouvrir();await m.souffle();m.effacer();await m.ouvrir({tmdb:43});
  v("autre titre : la carte du précédent n'est pas reprise",!m.carte,"présente");
  m=monde([{ok:false},BON]);await m.ouvrir();await m.souffle();await m.avancer(60000);
  v("refus du serveur (Enfants) : pas de carte, pas de relecture",!m.carte&&m.lus===1,m.lus);
  const LOCAL={ok:true,dans_mediatheque:true,eligible:false,etat:"aucun",raison:"Déjà sur le disque."};
  for(const o of [{type:"movie"},{type:"tv"}]){m=monde([LOCAL]);await m.ouvrir(o);await m.souffle();
    v("fichier déjà local ("+o.type+") : la page le dit, sans bouton",!!m.carte&&/Déjà sur le disque/.test(m.carte.html)&&!/<button/.test(m.carte.html),m.carte&&m.carte.html)}
  for(const r of ["Emplacement du fichier inconnu pour l'instant.","Pas encore dans la médiathèque."]){m=monde([Object.assign({},LOCAL,{raison:r})]);await m.ouvrir();await m.souffle();v("« "+r+" » : rien n'est affirmé",!m.carte,"présente")}
  console.log("pwa-garder-present : "+ok+" ok, "+ko+" échec(s)");process.exit(ko?1:0);
})();
