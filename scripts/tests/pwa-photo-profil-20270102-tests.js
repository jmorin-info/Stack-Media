"use strict";
const fs=require("fs"),vm=require("vm"),A=process.argv[2];let ok=0,ko=0;
const v=(n,c,d)=>{c?ok++:ko++;console.log((c?"  ok  ":"  ÉCHEC  ")+n+(c?"":" : "+JSON.stringify(d)))};
const src=fs.readFileSync(A+"/avatars.js","utf8"),pf=fs.readFileSync(A+"/profils.js","utf8");
const ctx={document:{createElement:()=>({}),head:{appendChild(){}}},console};ctx.window=ctx;vm.createContext(ctx);vm.runInContext(src,ctx);
const O=ctx.avatarOutils,V=O.VUE,couvre=E=>E.x<=1e-6&&E.y<=1e-6&&E.x+E.w*E.s>=V-1e-6&&E.y+E.h*E.s>=V-1e-6;
for(const [w,h] of [[4032,3024],[3024,4032],[500,500],[60,900]]){const E=O.centrer(w,h);v(`cadrage ${w}x${h} : couvre le rond, centré`,couvre(E)&&Math.abs(E.x+E.w*E.s/2-V/2)<1e-6,E);
  E.x=-9e9;E.y=9e9;O.borner(E);v(`cadrage ${w}x${h} : jamais de bord vide en glissant`,couvre(E),E);O.zoomer(E,9);v(`cadrage ${w}x${h} : zoom limité à 4`,E.z===4&&couvre(E),E);O.zoomer(E,0);v(`cadrage ${w}x${h} : retour à 1`,E.z===1&&couvre(E),E)}
{const E=O.centrer(1000,1000),p=(V/2-E.x)/E.s;O.zoomer(E,2);v("le zoom garde le centre",Math.abs((V/2-E.x)/E.s-p)<1e-6,E)}
v("douze dessins, identifiants et noms uniques",O.DESSINS.length===12&&new Set(O.DESSINS.map(d=>d[0])).size===12&&new Set(O.DESSINS.map(d=>d[1])).size===12);
for(const d of O.DESSINS){const s=d[3],o=(s.match(/<[a-z]+/g)||[]).length,f=(s.match(/\/>|<\/[a-z]+>/g)||[]).length;v("dessin bien formé : "+d[1],o===f&&!/href|script|url\(|undefined|NaN/.test(s),[o,f])}
v("aucun émoji, aucune adresse extérieure",!/[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}]/u.test(src)&&!/https?:\/\/(?!www\.w3\.org)/.test(src));
v("la photo est redessinée avant l'envoi (métadonnées perdues)",/toDataURL\("image\/jpeg"/.test(src)&&!/readAsDataURL/.test(src));
{const m=/const photoDe=.*\n/.exec(pf);const c={encodeURIComponent};vm.createContext(c);vm.runInContext(m[0].replace("const photoDe","photoDe"),c);
 v("sans photo ou empreinte douteuse : rien par-dessus l'initiale",c.photoDe({id:"a"})===""&&c.photoDe({id:"a",photo:'x" onerror="1'})===""&&c.photoDe(null)==="");v("avec photo : image locale de la bonne empreinte",/src="\/w\/profils\/photo\?id=parent&amp;v=0123456789"/.test(c.photoDe({id:"parent",photo:"0123456789"})))}
v("image illisible : elle s'efface, l'initiale reste",/classList\.contains\("pf-ph"\)\)t\.remove\(\)/.test(pf));
console.log("photo-profil (node) : "+ok+" ok, "+ko+" échec(s)");process.exit(ko?1:0);
