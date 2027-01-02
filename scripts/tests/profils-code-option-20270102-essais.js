/* essais.js (code-profil-20270102) : feuille de saisie du code (point 1), section « Code des profils » dans Réglages › Profils (point 2),
   et rendu identique tant que l'option est fermée (point 3). Rendu par node, hors navigateur et hors réseau (fausse-page.js du lot
   rien-au-repos). Compare aussi avec profils.js tel qu'il était au commit 785b492 (main) : seul le bloc « Code des profils » diffère.
   usage : node profils-code-option-20270102-essais.js DOSSIER_APP   (DOSSIER_APP = config/demandes/app de l'arbre) */
"use strict";
const path=require("path"),fs=require("fs"),cp=require("child_process");
const {creer}=require("./pwa-rien-au-repos-20261229/fausse-page.js");
const APP=path.resolve(process.argv[2]||path.join(__dirname,"..","..","config","demandes","app"));
const BASE_COMMIT="785b492";
let OK=0,KO=0;
function verifier(nom,cond,detail){console.log((cond?"  ok  ":"  ÉCHEC  ")+nom+(!cond&&detail!==undefined?" : "+String(typeof detail==="string"?detail:JSON.stringify(detail)).slice(0,300):""));if(cond)OK++;else KO++}

const PROFILS=[{id:"parent",nom:"Parent",couleur:"laiton",enfant:false,supprimable:false},{id:"enfants",nom:"Enfants",couleur:"bleu",enfant:true,supprimable:true},
  {id:"essai",nom:"Essai",couleur:"prune",enfant:false,supprimable:true}];

/* état du serveur simulé : option, identifiants des profils qui ont un code, et ce que la page envoie */
function serveur(etat){
  const E={envois:[]};
  E.reponses={
    "/w/profils":()=>({ok:true,profils:PROFILS,couleurs:{laiton:"#D4A54A",bleu:"#2B4A7A",prune:"#6E4A6B",ardoise:"#4A5A6E"},archives:0}),
    "/w/tv/profil":()=>({ok:true,profil:"parent",nom:"Parent",profils:PROFILS}),
    "/w/profil/code":(u,o)=>{if(o&&o.method==="POST"){const c=JSON.parse(o.body);E.envois.push({u:"/w/profil/code",c});
        if(c.action==="activer")etat.option=true;
        else if(c.action==="desactiver")etat.option=false;
        return {ok:true,message:"fait"}}
      return {ok:true,option:etat.option,avec:etat.avec.slice()}},
    "/w/profil":(u,o)=>{const c=o&&o.body?JSON.parse(o.body):{};E.envois.push({u:"/w/profil",c});
      if(c.profil==="essai"&&etat.option&&!etat.avec.includes("essai")) return {ok:true,profil:"essai"};
      if(c.profil==="essai"&&etat.option){if(c.code==="4821")return {ok:true,profil:"parent"};if(!c.code)return {ok:false,code_requis:true,message:"Code demandé pour « Essai »."};return {ok:false,code_requis:true,message:"Code incorrect (4 essai(s) restant(s))."}}
      return {ok:true,profil:c.profil==="enfants"?"enfants":"parent"}},
  };
  return E;
}

function page(profil,etat,extra){
  const S=serveur(etat);
  const P=creer({reponses:S.reponses,profil:profil||"parent",stock:Object.assign({qui:"parent"},(extra&&extra.stock)||{})});
  P.evaluer("window.MSGS=[];window.PROMPTS=0;window.prompt=()=>{window.PROMPTS++;return null};window.msg=t=>{MSGS.push(String(t))};"+
    "window.designFeuille=id=>document.getElementById(id);");
  P.S=S;P.etat=etat;
  return P;
}
async function laisser(P){for(let i=0;i<6;i++)await P.souffler()}
/* charge profils.js et lit le registre (profilsGerer le fait) : sans lui, liste() ne connaît que Parent et Enfants */
async function charger(P){P.charger(APP,"profils.js");await laisser(P);P.evaluer("profilsGerer()");await laisser(P)}
const sp=t=>String(t).replace(/\s+/g," ");
const feuille=(P,id)=>P.id(id).querySelector(".d-feuille-c");
const contenu=(P,id)=>feuille(P,id).innerHTML||"";
const envois=(P,u)=>P.S.envois.filter(x=>x.u===u);

(async()=>{
  /* ---------------- point 1 : feuille de saisie masquée au lieu de window.prompt ---------------- */
  console.log("point 1 : saisie du code en feuille (type password, pavé numérique), jamais window.prompt");
  {
    const etat={option:true,avec:["essai"]};const P=page("parent",etat);await charger(P);
    P.evaluer("profilsChoisir('essai')");await laisser(P);
    const h=contenu(P,"pf-saisie");
    verifier("la feuille « Code du profil » s'ouvre à la demande de code",P.id("pf-saisie").open===true,P.id("pf-saisie").open);
    verifier("le champ est de type password, pavé numérique, 8 caractères au plus",/type="password"/.test(h)&&/inputmode="numeric"/.test(h)&&/maxlength="8"/.test(h),h.slice(0,300));
    verifier("aucune boîte window.prompt",(P.evaluer("window.PROMPTS"))===0,P.evaluer("window.PROMPTS"));
    verifier("première demande : rien n'est encore envoyé avec un code",envois(P,"/w/profil").every(x=>!x.c.code));
    /* mauvais code */
    P.id("pf-saisie").querySelector(".d-feuille-c").querySelector("#pfs-code").value="0000";
    feuille(P,"pf-saisie").querySelector("form").onsubmit({preventDefault(){}});await laisser(P);
    let e=envois(P,"/w/profil").slice(-1)[0];
    verifier("mauvais code : envoyé au serveur (code seulement, pas en clair ailleurs)",e&&e.c.code==="0000",e);
    verifier("mauvais code : message du serveur affiché, la feuille est fermée",P.evaluer("MSGS").some(t=>/Code incorrect/.test(t))&&P.id("pf-saisie").open===false,P.evaluer("MSGS"));
    /* code trop court : refusé sans envoi */
    const avant=envois(P,"/w/profil").length;
    P.evaluer("profilsChoisir('essai')");await laisser(P);
    P.id("pf-saisie").querySelector(".d-feuille-c").querySelector("#pfs-code").value="12";
    feuille(P,"pf-saisie").querySelector("form").onsubmit({preventDefault(){}});await laisser(P);
    verifier("code de 2 chiffres : aucun envoi, message de format",envois(P,"/w/profil").length===avant+1&&P.evaluer("MSGS").some(t=>/4 à 8 chiffres/.test(t)),{avant,apres:envois(P,"/w/profil").length});
    /* bon code */
    P.id("pf-saisie").querySelector(".d-feuille-c").querySelector("#pfs-code").value="4821";
    feuille(P,"pf-saisie").querySelector("form").onsubmit({preventDefault(){}});await laisser(P);
    e=envois(P,"/w/profil").slice(-1)[0];
    verifier("bon code : envoyé et accepté",e&&e.c.code==="4821"&&e.c.profil==="essai",e);
    verifier("aucune boîte window.prompt, même après les essais",P.evaluer("window.PROMPTS")===0);
  }
  /* annuler la saisie : rien n'est envoyé avec un code, la feuille se ferme */
  {
    const etat={option:true,avec:["essai"]};const P=page("parent",etat);await charger(P);
    P.evaluer("profilsChoisir('essai')");await laisser(P);
    P.id("pf-saisie").querySelector(".d-feuille-c").querySelector("[data-pfs-non]").onclick();await laisser(P);
    verifier("Annuler : feuille fermée, aucun code envoyé",P.id("pf-saisie").open===false&&envois(P,"/w/profil").every(x=>!x.c.code));
  }

  /* ---------------- point 2 : section « Code des profils » (adultes seulement) ---------------- */
  console.log("point 2 : section « Code des profils » dans Réglages › Profils");
  {
    const etat={option:false,avec:[]};const P=page("parent",etat);await charger(P);
    P.evaluer("profilsGerer()");await laisser(P);
    const h=contenu(P,"pf-gerer");
    verifier("adulte, option fermée : la section est là",/Code des profils/.test(h));
    verifier("option fermée : un seul interrupteur « Code par profil », « désactivé »",(h.match(/data-cd-sw/g)||[]).length===1&&/Code par profil<small>désactivé<\/small>/.test(h));
    verifier("option fermée : aucune ligne de profil ni de code dans la section",!/data-cd="/.test(h));
  }
  {
    const etat={option:true,avec:["essai"]};const P=page("parent",etat);await charger(P);
    P.evaluer("profilsGerer()");await laisser(P);
    const h=contenu(P,"pf-gerer");
    verifier("option ouverte : Essai « Code défini », Parent « Pas de code », Enfants absent",/data-cd="essai"[\s\S]*Code défini/.test(h)&&/data-cd="parent"[\s\S]*Pas de code/.test(h)&&!/data-cd="enfants"/.test(h));
  }
  {
    const etat={option:false,avec:[]};const P=page("enfants",etat);await charger(P);
    P.evaluer("profilsGerer()");await laisser(P);
    verifier("profil Enfants : aucune section de code",!/Code des profils/.test(contenu(P,"pf-gerer")));
  }
  {
    /* activer depuis le bouton de la section */
    const etat={option:false,avec:[]};const P=page("parent",etat);await charger(P);
    P.evaluer("profilsGerer()");await laisser(P);
    feuille(P,"pf-gerer").onchange({target:{closest:s=>s==="[data-cd-sw]"?{}:null,checked:true}});await laisser(P);
    verifier("interrupteur ouvert : l'option est activée sur le serveur",P.S.envois.some(x=>x.u==="/w/profil/code"&&x.c.action==="activer")&&etat.option===true);
  }
  {
    /* fermer demande le code actuel quand des codes existent */
    const etat={option:true,avec:["essai"]};const P=page("parent",etat);await charger(P);
    P.evaluer("profilsGerer()");await laisser(P);
    feuille(P,"pf-gerer").onchange({target:{closest:s=>s==="[data-cd-sw]"?{}:null,checked:false}});await laisser(P);
    verifier("fermer : le code actuel est demandé (feuille)",P.id("pf-saisie").open===true&&/Code actuel/.test(contenu(P,"pf-saisie")));
    P.id("pf-saisie").querySelector(".d-feuille-c").querySelector("#pfs-actuel").value="4821";
    feuille(P,"pf-saisie").querySelector("form").onsubmit({preventDefault(){}});await laisser(P);
    verifier("fermer avec le code : désactivation envoyée avec code_actuel, option fermée",P.S.envois.some(x=>x.u==="/w/profil/code"&&x.c.action==="desactiver"&&x.c.code_actuel==="4821")&&etat.option===false);
  }
  {
    /* profil avec code : changer (code actuel exigé), retirer ; profil sans code : définir */
    const etat={option:true,avec:["essai"]};const P=page("parent",etat);await charger(P);
    P.evaluer("profilsGerer()");await laisser(P);
    feuille(P,"pf-gerer").onclick({target:{closest:s=>s==="[data-cd]"?{dataset:{cd:"essai"}}:null}});await laisser(P);
    const h=contenu(P,"pf-saisie");
    verifier("Essai (code défini) : feuille « Changer le code » avec code actuel et bouton « Retirer le code »",/Changer le code/.test(h)&&/Retirer le code/.test(h)&&/Code actuel/.test(h));
    P.id("pf-saisie").querySelector(".d-feuille-c").querySelector("#pfs-actuel").value="4821";
    P.id("pf-saisie").querySelector(".d-feuille-c").querySelector("#pfs-nouveau").value="1357";
    feuille(P,"pf-saisie").querySelector("form").onsubmit({preventDefault(){}});await laisser(P);
    verifier("changer : envoi definir avec le code actuel et le nouveau",P.S.envois.some(x=>x.u==="/w/profil/code"&&x.c.action==="definir"&&x.c.code_actuel==="4821"&&x.c.code==="1357"));
    /* retirer */
    feuille(P,"pf-gerer").onclick({target:{closest:s=>s==="[data-cd]"?{dataset:{cd:"essai"}}:null}});await laisser(P);
    P.id("pf-saisie").querySelector(".d-feuille-c").querySelector("#pfs-actuel").value="4821";
    feuille(P,"pf-saisie").querySelector("[data-pfs-sec]").onclick();await laisser(P);
    verifier("retirer : envoi effacer avec le code actuel",P.S.envois.some(x=>x.u==="/w/profil/code"&&x.c.action==="effacer"&&x.c.code_actuel==="4821"));
    /* définir sur le profil sans code */
    feuille(P,"pf-gerer").onclick({target:{closest:s=>s==="[data-cd]"?{dataset:{cd:"parent"}}:null}});await laisser(P);
    verifier("Parent (sans code) : feuille « Définir le code », sans code actuel",/Définir le code/.test(contenu(P,"pf-saisie"))&&!/Code actuel/.test(contenu(P,"pf-saisie")));
    P.id("pf-saisie").querySelector(".d-feuille-c").querySelector("#pfs-nouveau").value="2468";
    feuille(P,"pf-saisie").querySelector("form").onsubmit({preventDefault(){}});await laisser(P);
    verifier("définir : envoi definir sans code actuel",P.S.envois.some(x=>x.u==="/w/profil/code"&&x.c.action==="definir"&&x.c.profil==="parent"&&x.c.code==="2468"&&!x.c.code_actuel));
  }

  /* ---------------- point 3 : option fermée = rendu identique à la version de main, hors le bloc « Code des profils » ---------------- */
  console.log("point 3 : option fermée, aucun autre changement visible");
  {
    let ancien=null;
    try{ancien=cp.execFileSync("git",["-C",APP,"show",BASE_COMMIT+":config/demandes/app/profils.js"],{encoding:"utf8",maxBuffer:8e6})}catch(e){ancien=null}
    verifier("la version de main (785b492) est lisible",typeof ancien==="string"&&ancien.length>1000,"git show indisponible");
    const rendre=async(texte,profil)=>{const etat={option:false,avec:[]};const P=page(profil,etat);
      const tmp=path.join(require("os").tmpdir(),"pf-base-"+process.pid+".js");fs.writeFileSync(tmp,texte);
      P.charger(path.dirname(tmp),path.basename(tmp));await laisser(P);P.evaluer("profilsGerer()");await laisser(P);fs.unlinkSync(tmp);
      return {h:contenu(P,"pf-gerer"),feuilleProfil:null,erreurs:P.erreurs}};
    if(ancien){
      const actuel=fs.readFileSync(path.join(APP,"profils.js"),"utf8");
      const a=await rendre(ancien,"parent"),b=await rendre(actuel,"parent");
      const sansBloc=b.h.replace(/<h3 class="d-groupe-t" id="pf-cd-t">[\s\S]*?<\/label><\/div>/,"");
      verifier("option fermée (adulte) : Réglages › Profils identique à main, hors le bloc « Code des profils »",sp(sansBloc)===sp(a.h),{longueurs:[a.h.length,sansBloc.length]});
      verifier("option fermée : le bloc ajouté ne contient qu'un interrupteur « désactivé »",(b.h.match(/<h3 class="d-groupe-t" id="pf-cd-t">[\s\S]*?<\/label><\/div>/)||[""])[0].match(/data-cd-sw/g)?.length===1);
      verifier("aucune erreur de script (branche, option fermée)",b.erreurs.length===0,b.erreurs[0]);
      const e=await rendre(ancien,"enfants"),f=await rendre(actuel,"enfants");
      verifier("profil Enfants : rendu identique à main (rien de neuf)",sp(e.h)===sp(f.h),{});
    }
  }

  console.log(`\n${OK+KO} vérifications, ${OK} réussies, ${KO} en échec`);
  process.exit(KO?1:0);
})().catch(e=>{console.log("ÉCHEC : essai interrompu : "+String(e&&e.stack||e));process.exit(1)});
