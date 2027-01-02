/* assistant_plus.js (v1.0.2, lot assistant) : affichage des réponses « diagnostic », « rapport » et « pourquoi » de l'assistant. Second paquet (data-plus-tard).
   Tout texte vient du serveur et passe par textContent (pas de HTML injecté). Les gestes sont des CONSEILS en texte : aucun bouton d'exécution. Aucun émoji. */
(()=>{"use strict";
const el=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e};
window.v102Assistant=(rep,f)=>{
  if(Array.isArray(f.lignes)&&f.lignes.length){const d=el("div","as-txt");f.lignes.slice(0,40).forEach(l=>{if(typeof l==="string"&&l.trim())d.appendChild(el("p",null,l))});rep.appendChild(d)}
  if(typeof f.conseil==="string"&&f.conseil){rep.appendChild(el("div","as-txt","Conseil : "+f.conseil))}
  if(typeof f.rapport==="string"&&f.rapport){
    const pre=el("pre","as-txt",f.rapport);pre.style.whiteSpace="pre-wrap";pre.style.overflowWrap="anywhere";pre.style.maxHeight="50vh";pre.style.overflow="auto";rep.appendChild(pre);
    const b=el("button",null,"Enregistrer le rapport");b.type="button";b.style.minHeight="44px";
    b.onclick=()=>{try{const u=URL.createObjectURL(new Blob([f.rapport],{type:"text/markdown;charset=utf-8"}));const a=document.createElement("a");a.href=u;a.download="rapport-technique.md";document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(u),2000)}catch(e){}};
    rep.appendChild(b)}
};
})();
