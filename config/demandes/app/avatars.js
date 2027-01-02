/* avatars.js (02/01/2027, demande du propriétaire) : choisir ou importer la photo d'un profil. Second paquet (data-plus-tard) ; serveur : photos_profil.py.
   window.avatarChoisir(nom, suite) ouvre la feuille « Photo de profil » : des dessins (originaux, faits pour la page) ou une photo de l'appareil, à cadrer
   du doigt. suite(image) reçoit un carré JPEG de 320 px redessiné ici (le lieu et l'appareil notés dans la photo d'origine n'y sont donc plus), ou "" pour
   revenir à l'initiale. Rien n'est envoyé par ce fichier : c'est profils.js qui enregistre. */
"use strict";
(function(){
const COTE=320,VUE=240;
const oeil=(x,y,r=4)=>`<circle cx="${x}" cy="${y}" r="${r}" fill="#1b1714"/><circle cx="${x+1.4}" cy="${y-1.5}" r="${r*.34}" fill="#fff"/>`;
const sourire=(y,c="#1b1714",l=8)=>`<path d="M${50-l} ${y}q${l} ${l} ${l*2} 0" fill="none" stroke="${c}" stroke-width="2.6" stroke-linecap="round"/>`;
const nez=(y,c="#1b1714")=>`<path d="M45.5 ${y}h9l-4.5 5z" fill="${c}" stroke="${c}" stroke-width="1.5" stroke-linejoin="round"/>`;
/* [identifiant, nom lu à voix haute, fond, dessin] */
const DESSINS=[
["renard","Renard","#2f5d62",`<path d="M20 22l20 14h20l20-14-3 34q-4 24-27 30-23-6-27-30z" fill="#e07b39"/><path d="M24 54q14 0 26 18 12-18 26-18-4 26-26 32-22-6-26-32z" fill="#fff3e2"/>${oeil(37,50)}${oeil(63,50)}${nez(69)}`],
["chat","Chat","#6e4a6b",`<path d="M22 20l18 14h20l18-14v36q0 28-28 28t-28-28z" fill="#3b3a44"/><path d="M27 29l9 8-9 6zM73 29l-9 8 9 6z" fill="#e6a4a4"/><ellipse cx="37" cy="52" rx="6.5" ry="7" fill="#e9c46a"/><ellipse cx="63" cy="52" rx="6.5" ry="7" fill="#e9c46a"/><ellipse cx="37" cy="52" rx="2" ry="6" fill="#1b1714"/><ellipse cx="63" cy="52" rx="2" ry="6" fill="#1b1714"/>${nez(62,"#e6a4a4")}${sourire(70,"#e8e2d8",6)}`],
["panda","Panda","#4f7a5a",`<circle cx="27" cy="29" r="11" fill="#1f1d22"/><circle cx="73" cy="29" r="11" fill="#1f1d22"/><circle cx="50" cy="54" r="32" fill="#f7f4ee"/><ellipse cx="37" cy="51" rx="8" ry="10" transform="rotate(25 37 51)" fill="#1f1d22"/><ellipse cx="63" cy="51" rx="8" ry="10" transform="rotate(-25 63 51)" fill="#1f1d22"/><circle cx="38" cy="50" r="3" fill="#fff"/><circle cx="62" cy="50" r="3" fill="#fff"/>${nez(63)}${sourire(71)}`],
["ours","Ours","#9a5b3c",`<circle cx="28" cy="30" r="11" fill="#5b3a24"/><circle cx="72" cy="30" r="11" fill="#5b3a24"/><circle cx="50" cy="54" r="31" fill="#7a5033"/><ellipse cx="50" cy="66" rx="15" ry="12" fill="#e5c7a2"/>${oeil(38,48)}${oeil(62,48)}${nez(61)}${sourire(69,"#1b1714",5)}`],
["hibou","Hibou","#2b4a7a",`<path d="M22 24q14 4 28 4t28-4v32q0 30-28 30T22 56z" fill="#8c6a4a"/><circle cx="37" cy="48" r="13" fill="#fff3e2"/><circle cx="63" cy="48" r="13" fill="#fff3e2"/>${oeil(38,48,6)}${oeil(62,48,6)}<path d="M45 57h10l-5 10z" fill="#e9a23b"/><path d="M36 72q7 6 14 0 7 6 14 0" fill="none" stroke="#5d4430" stroke-width="2.5" stroke-linecap="round"/>`],
["grenouille","Grenouille","#d4a54a",`<circle cx="31" cy="34" r="13" fill="#5fa055"/><circle cx="69" cy="34" r="13" fill="#5fa055"/><ellipse cx="50" cy="58" rx="33" ry="26" fill="#5fa055"/><circle cx="31" cy="33" r="8" fill="#fff"/><circle cx="69" cy="33" r="8" fill="#fff"/>${oeil(32,33)}${oeil(68,33)}<path d="M30 60q20 18 40 0" fill="none" stroke="#264d22" stroke-width="3" stroke-linecap="round"/>`],
["robot","Robot","#4a5a6e",`<path d="M50 14v12" stroke="#c9d3dd" stroke-width="3"/><circle cx="50" cy="13" r="4.5" fill="#e5484d"/><rect x="22" y="26" width="56" height="50" rx="12" fill="#c9d3dd"/><rect x="29" y="37" width="42" height="18" rx="9" fill="#1d2733"/><circle cx="40" cy="46" r="4.5" fill="#6fe3d6"/><circle cx="60" cy="46" r="4.5" fill="#6fe3d6"/><path d="M38 65h24M44 62v6M50 62v6M56 62v6" stroke="#1d2733" stroke-width="2.4" stroke-linecap="round"/>`],
["fantome","Fantôme","#3b2f5c",`<path d="M24 84V48q0-28 26-28t26 28v36l-9-7-8 7-9-7-9 7-8-7z" fill="#f4f1fb"/>${oeil(40,48,5)}${oeil(60,48,5)}<ellipse cx="50" cy="62" rx="5" ry="6.5" fill="#1b1714"/>`],
["astronaute","Astronaute","#16233f",`<circle cx="18" cy="22" r="1.6" fill="#fff"/><circle cx="82" cy="30" r="1.3" fill="#fff"/><circle cx="78" cy="14" r="1.8" fill="#fff"/><circle cx="50" cy="52" r="32" fill="#eef1f5"/><rect x="25" y="36" width="50" height="34" rx="17" fill="#22304d"/><path d="M33 46q4-6 12-6" fill="none" stroke="#8fb4ff" stroke-width="3.5" stroke-linecap="round"/><path d="M26 86q24-14 48 0v14H26z" fill="#eef1f5"/><rect x="44" y="84" width="12" height="8" rx="2" fill="#e07b39"/>`],
["popcorn","Pop-corn","#7c2230",`<g fill="#fff1c9"><circle cx="34" cy="36" r="10"/><circle cx="50" cy="28" r="11"/><circle cx="66" cy="36" r="10"/><circle cx="42" cy="42" r="9"/><circle cx="59" cy="42" r="9"/></g><path d="M26 44h48l-7 42H33z" fill="#f7f4ee"/><path d="M36 44h9l1 42h-7zM55 44h9l-3 42h-7z" fill="#d8434e"/>${oeil(43,62)}${oeil(57,62)}${sourire(69,"#1b1714",5)}`],
["clap","Clap de cinéma","#1f1d22",`<rect x="20" y="42" width="60" height="38" rx="5" fill="#f2eee6"/><g transform="rotate(-10 20 40)"><rect x="20" y="27" width="60" height="12" rx="3" fill="#f2eee6"/><path d="M28 27h9l-6 12h-9zM46 27h9l-6 12h-9zM64 27h9l-6 12h-9z" fill="#1f1d22"/></g><path d="M44 52l16 9-16 9z" fill="#d4a54a"/>`],
["dragon","Dragon","#245c4a",`<path d="M30 30l-8-14 16 8zM70 30l8-14-16 8z" fill="#f2c14e"/><path d="M22 44q0-20 28-20t28 20q0 14-8 22-2 20-20 20t-20-20q-8-8-8-22z" fill="#58b368"/><ellipse cx="50" cy="70" rx="17" ry="12" fill="#8fd694"/><circle cx="44" cy="68" r="2.2" fill="#1b1714"/><circle cx="56" cy="68" r="2.2" fill="#1b1714"/>${oeil(37,47,5)}${oeil(63,47,5)}${sourire(74,"#1b1714",7)}`]];
const svg=(d,t)=>`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" width="${t}" height="${t}"><rect width="100" height="100" fill="${d[2]}"/>${d[3]}</svg>`;
const adresse=(d,t)=>"data:image/svg+xml;charset=utf-8,"+encodeURIComponent(svg(d,t));
const dire=(t,s)=>{if(typeof window.msg==="function")window.msg(t,s)};
const IMG=`<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><rect width="18" height="18" x="3" y="3" rx="2" ry="2"/><circle cx="9" cy="9" r="2"/><path d="m21 15-3.1-3.1a2 2 0 0 0-2.8 0L6 21"/></svg>`;   /* Lucide « image » (ISC) */
const ic=n=>window.ic?window.ic(n):"";

/* cadrage : fonctions pures (essai : scripts/tests/pwa-photo-profil-20270102-tests.js) ; l'image couvre toujours tout le carré */
function borner(E){const s=E.z*Math.max(VUE/E.w,VUE/E.h),L=E.w*s,H=E.h*s;E.s=s;E.x=Math.min(0,Math.max(VUE-L,E.x));E.y=Math.min(0,Math.max(VUE-H,E.y));return E}
function centrer(w,h){const s=Math.max(VUE/w,VUE/h);return borner({w,h,z:1,x:(VUE-w*s)/2,y:(VUE-h*s)/2})}
function zoomer(E,z){const a=E.s,cx=(VUE/2-E.x)/a,cy=(VUE/2-E.y)/a;E.z=Math.min(4,Math.max(1,z));const s=E.z*Math.max(VUE/E.w,VUE/E.h);E.x=VUE/2-cx*s;E.y=VUE/2-cy*s;return borner(E)}

function charger(src){return new Promise((ok,non)=>{const i=new Image();i.onload=()=>ok(i);i.onerror=non;i.src=src})}
function carre(img,E){   /* -> data:image/jpeg, 320 px ; E absent : image entière (dessin) */
  const c=document.createElement("canvas");c.width=c.height=COTE;const x=c.getContext("2d");x.fillStyle="#1f1d22";x.fillRect(0,0,COTE,COTE);x.imageSmoothingQuality="high";
  const k=COTE/VUE;if(E)x.drawImage(img,E.x*k,E.y*k,E.w*E.s*k,E.h*E.s*k);else x.drawImage(img,0,0,COTE,COTE);
  return c.toDataURL("image/jpeg",.86);
}

window.avatarChoisir=(nom,suite)=>{
  if(!window.designFeuille)return;
  const f=window.designFeuille("av-feuille","Photo de profil"),c=f.querySelector(".d-feuille-c");
  const fin=v=>{f.close();suite(v)};
  const accueil=()=>{
    c.innerHTML=`<div class="d-liste"><button type="button" class="pf-ligne" data-av-import>${IMG}<span class="pf-lib">Choisir une photo<small>Depuis cet appareil ; elle reste à la maison</small></span></button></div>
      <input type="file" accept="image/*" id="av-fichier" hidden aria-hidden="true" tabindex="-1">
      <h3 class="d-groupe-t" id="av-t">Ou un dessin</h3><div class="av-grille" role="group" aria-labelledby="av-t">${DESSINS.map(d=>`<button type="button" data-av="${d[0]}" aria-label="${d[1]}"><img src="${adresse(d,96)}" alt="" width="72" height="72"></button>`).join("")}</div>
      <div class="d-liste"><button type="button" class="pf-ligne" data-av-aucune>${ic("user-round")}<span class="pf-lib">Revenir à l'initiale<small>Sans photo, sur la couleur du profil</small></span></button></div>`;
    c.querySelector("#av-fichier").onchange=async e=>{const g=e.target.files&&e.target.files[0];if(!g)return;const u=URL.createObjectURL(g);
      try{cadrer(await charger(u))}catch(x){dire("Cette image ne s'ouvre pas. Essaie avec une autre photo.","err")}finally{setTimeout(()=>URL.revokeObjectURL(u),0);e.target.value=""}};
  };
  const cadrer=img=>{
    const E=centrer(img.naturalWidth||img.width,img.naturalHeight||img.height);
    c.innerHTML=`<p class="av-aide" id="av-aide">Fais glisser la photo pour la placer.</p><canvas class="av-vue" width="${VUE*2}" height="${VUE*2}" tabindex="0" role="img" aria-label="Aperçu de la photo de ${String(nom||"ce profil").replace(/[<>&"]/g,"")}. Flèches pour la déplacer."></canvas>
      <label class="av-zoom" for="av-z">Agrandir</label><input type="range" id="av-z" min="1" max="4" step="0.02" value="1">
      <div class="pf-bts"><button type="button" class="pf-ok-bt" data-av-ok>Utiliser cette photo</button><button type="button" class="av-retour" data-av-retour>En choisir une autre</button></div>`;
    const v=c.querySelector(".av-vue"),x=v.getContext("2d"),z=c.querySelector("#av-z");
    const dessiner=()=>{x.fillStyle="#1f1d22";x.fillRect(0,0,VUE*2,VUE*2);x.drawImage(img,E.x*2,E.y*2,E.w*E.s*2,E.h*E.s*2)};dessiner();
    const P=new Map();let ecart=0;
    const dist=()=>{const [a,b]=[...P.values()];return Math.hypot(a.x-b.x,a.y-b.y)};
    v.onpointerdown=e=>{try{v.setPointerCapture(e.pointerId)}catch(_){}P.set(e.pointerId,{x:e.clientX,y:e.clientY});if(P.size===2)ecart=dist()};
    v.onpointermove=e=>{const p=P.get(e.pointerId);if(!p)return;const k=VUE/(v.getBoundingClientRect().width||VUE);
      if(P.size===1){E.x+=(e.clientX-p.x)*k;E.y+=(e.clientY-p.y)*k;borner(E)}
      P.set(e.pointerId,{x:e.clientX,y:e.clientY});
      if(P.size===2){const d=dist();if(ecart>0&&d>0){zoomer(E,E.z*d/ecart);z.value=E.z}ecart=d}dessiner()};
    v.onpointerup=v.onpointercancel=e=>{P.delete(e.pointerId);ecart=0};
    v.onkeydown=e=>{const D={ArrowLeft:[12,0],ArrowRight:[-12,0],ArrowUp:[0,12],ArrowDown:[0,-12]}[e.key];if(!D)return;e.preventDefault();E.x+=D[0];E.y+=D[1];borner(E);dessiner()};
    z.oninput=()=>{zoomer(E,+z.value);dessiner()};
    c.querySelector("[data-av-retour]").onclick=ev=>{ev.stopPropagation();accueil()};
    c.querySelector("[data-av-ok]").onclick=ev=>{ev.stopPropagation();let u="";try{u=carre(img,E)}catch(_){}if(!u.startsWith("data:image/jpeg")){dire("Cette photo n'a pas pu être préparée.","err");return}fin(u)};
    v.focus({preventScroll:true});
  };
  accueil();
  c.onclick=async e=>{
    if(e.target.closest("[data-av-import]")){c.querySelector("#av-fichier").click();return}
    if(e.target.closest("[data-av-aucune]")){fin("");return}
    const b=e.target.closest("[data-av]");if(!b)return;const d=DESSINS.find(x=>x[0]===b.dataset.av);if(!d)return;
    try{fin(carre(await charger(adresse(d,COTE))))}catch(x){dire("Ce dessin n'a pas pu être préparé.","err")}
  };
  if(!f.open)f.showModal();
};
window.avatarOutils={centrer,borner,zoomer,DESSINS,VUE,COTE};
const st=document.createElement("style");
st.textContent=`.av-grille{display:grid;grid-template-columns:repeat(auto-fill,minmax(76px,1fr));gap:12px;margin:0 16px 16px;justify-items:center}
.av-grille button{padding:2px;border:0;border-radius:50%;background:none;cursor:pointer;min-width:76px;min-height:76px}
.av-grille img{display:block;width:72px;height:72px;border-radius:50%}
.av-grille button:hover img{outline:2px solid var(--t2);outline-offset:2px}.av-grille button:focus-visible{outline:3px solid var(--laiton);outline-offset:2px}
.av-aide{margin:0 16px 12px;font-size:14px;color:var(--t2);text-align:center}
.av-vue{display:block;width:${VUE}px;height:${VUE}px;margin:0 auto 16px;border-radius:50%;touch-action:none;cursor:grab;background:var(--s2)}
.av-vue:focus-visible{outline:3px solid var(--laiton);outline-offset:3px}
.av-zoom{display:block;margin:0 16px 4px;font-size:14px;color:var(--t2)}#av-z{display:block;width:calc(100% - 32px);margin:0 16px;height:44px;accent-color:var(--laiton)}
#av-feuille .pf-bts{margin:12px 16px 16px}#av-feuille .av-retour{background:var(--s2);color:var(--t1)}`;
document.head.appendChild(st);
})();
