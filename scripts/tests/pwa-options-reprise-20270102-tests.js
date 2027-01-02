/* Fiche sans aucune option après une lecture ratée de /w/options (retour du propriétaire, iPhone, 02/01/2027). blocOptions est extrait d'options.js et joué dans node.
   usage : node pwa-options-reprise-20270102-tests.js [options.js] */
"use strict";
const fs=require("fs"),path=require("path"),vm=require("vm");
const S=fs.readFileSync(process.argv[2]||path.join(__dirname,"..","..","config","demandes","app","options.js"),"utf-8");
const a=S.indexOf("let seqO=0;"),b=S.indexOf("window.blocOptions=blocOptions;"),f=/\$\("#fiche"\)\.addEventListener\("close",.*?\);\n/s.exec(S);
let ok=0,ko=0;const v=(n,c,d)=>{c?ok++:ko++;console.log((c?"  ok  ":"  ÉCHEC  ")+n+(c?"":" : "+d))};
if(a<0||b<a||!f){console.log("  ÉCHEC  blocOptions introuvable");process.exit(1)}
function monde(lectures){
  const T=[];let now=0,id=0,el=null,lus=0,fermer=null,sans=0;
  const zone={isConnected:true,firstChild:null,insertBefore:n=>{el=n}},fiche={open:true,addEventListener:(t,g)=>{fermer=g}};
  const ctx={window:{ficheN:1,ficheSansOptions:()=>{sans++}},document:{querySelector:()=>zone,querySelectorAll:()=>[],createElement:()=>({}),getElementById:i=>i==="f-options"?el:null},
    $:()=>fiche,esc:String,profil:"parent",legende:"",suivi:null,OPT:null,carteRegarder:()=>"x",carteTele:()=>"y",blocSerie:()=>"z",montrerOnglet(){},
    setTimeout:(g,ms)=>{T.push({id:++id,g,t:now+ms});return id},clearTimeout:h=>{const i=T.findIndex(x=>x.id===h);if(i>=0)T.splice(i,1)},
    j:async()=>{const r=lectures[Math.min(lus,lectures.length-1)];lus++;if(r==="panne")throw new Error("réseau");return r}};
  vm.createContext(ctx);vm.runInContext(S.slice(a,b)+f[0]+";this.bloc=blocOptions;",ctx);
  const souffle=async()=>{for(let i=0;i<20;i++)await Promise.resolve()};
  return {ctx,fiche,get el(){return el},get lus(){return lus},get sans(){return sans},get minuteries(){return T.length},fermer:()=>{fiche.open=false;fermer()},
    ouvrir:async(o,s)=>{await ctx.bloc(Object.assign({type:"movie",tmdb:42},o),s);await souffle()},
    avancer:async ms=>{const fin=now+ms;for(;;){T.sort((x,y)=>x.t-y.t);if(!T.length||T[0].t>fin)break;const x=T.shift();now=x.t;x.g();await souffle()}now=fin}};
}
const BON={ok:true,telecharger:{present:true},episodes:[]};
(async()=>{
  let m=monde([BON]);await m.ouvrir();v("lecture réussie : options là, aucune relecture",!!m.el&&m.lus===1&&!m.minuteries,m.lus);
  for(const t of ["movie","tv"]){m=monde(["panne",BON]);await m.ouvrir({type:t});await m.avancer(5000);v("lecture ratée ("+t+") : les options arrivent en moins de 5 s",!!m.el,"lectures "+m.lus)}
  m=monde(["panne","panne","panne",BON]);await m.ouvrir();await m.avancer(20000);v("trois ratés : les options arrivent en moins de 20 s",!!m.el,"lectures "+m.lus);
  v("la place gardée du bouton principal est toujours retirée à l'échec",m.sans>=1,m.sans);
  m=monde(["panne"]);await m.ouvrir();await m.avancer(600000);v("panne durable : arrêt après quelques essais",m.lus>=3&&m.lus<=6&&!m.minuteries,m.lus+" lectures");
  m=monde(["panne",BON]);await m.ouvrir();m.fermer();await m.avancer(60000);v("fiche fermée : rien n'est relu",m.lus===1&&!m.minuteries,m.lus);
  m=monde(["panne",BON]);await m.ouvrir();m.ctx.window.ficheN=2;await m.avancer(60000);v("autre fiche : rien n'est relu",m.lus===1&&!m.el,m.lus);
  m=monde([BON,"panne"]);await m.ouvrir({type:"tv"});await m.ouvrir({type:"tv"},2);await m.avancer(60000);v("options déjà là, saison ratée : elles restent, pas de boucle",!!m.el&&m.lus===2,m.lus);
  m=monde(["panne","panne",BON]);await m.ouvrir();await m.ouvrir();await m.avancer(60000);v("deux demandes ratées : une seule chaîne de reprise",!!m.el&&m.lus===3,m.lus);
  m=monde([{ok:false,refuse:true,message:"non"}]);await m.ouvrir();await m.avancer(60000);v("titre refusé : pas de relecture",m.lus===1,m.lus);
  console.log("pwa-options-reprise : "+ok+" ok, "+ko+" échec(s)");process.exit(ko?1:0);
})();
