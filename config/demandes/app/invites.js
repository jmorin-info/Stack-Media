/* invites.js (v1.0.2, lot foyer) : invités temporaires, dans Réglages > Profils. Second paquet (data-plus-tard).
   Serveur : GET|POST /w/foyer/invites (foyer.py), profil adulte seulement. Un invité expire seul, ne nourrit pas les goûts, ne peut pas demander ni régler.
   Aucun mot de passe ni code. Textes par textContent (jamais innerHTML avec une donnée). Classes du style Verre déjà présentes (profils.js). */
(()=>{"use strict";
const ENT={"Content-Type":"application/json","X-Requested-With":"demandes"};
const DUREES=[[1,"1 heure"],[6,"6 heures"],[24,"1 jour"],[72,"3 jours"],[168,"7 jours"]];
const el=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;if(x!=null)e.textContent=x;return e};
const dire=t=>{if(window.msg)window.msg(t);else{const m=document.getElementById("msg");if(m)m.textContent=t}};
const reste=s=>s>=86400?Math.round(s/86400)+" j":s>=3600?Math.round(s/3600)+" h":Math.max(1,Math.round(s/60))+" min";
async function lire(){try{const r=await fetch("/w/foyer/invites",{credentials:"same-origin",cache:"no-store"});return r.ok?await r.json():null}catch(e){return null}}
async function creer(c){try{const r=await fetch("/w/foyer/invites",{method:"POST",credentials:"same-origin",headers:ENT,body:JSON.stringify(c)});const d=await r.json().catch(()=>({}));return Object.assign({ok:r.ok},d)}catch(e){return {ok:false,message:"Pas de réponse. Réessaie dans un moment."}}}
function feuilleNouveau(retour){
  const f=window.designFeuille("pf-invite","Inviter quelqu'un");const c=f.querySelector(".d-feuille-c");c.textContent="";
  const form=el("form","pf-form");form.noValidate=true;
  const l1=el("label",null,"Nom (facultatif)");l1.htmlFor="iv-nom";const nom=el("input");nom.id="iv-nom";nom.type="text";nom.maxLength=20;nom.autocomplete="off";
  const l2=el("label",null,"Pendant");l2.htmlFor="iv-h";const h=el("select");h.id="iv-h";h.style.minHeight="44px";DUREES.forEach(([v,t],i)=>{const o=el("option",null,t);o.value=v;if(i===2)o.selected=true;h.appendChild(o)});
  const cas=el("label","pf-case pf-int");const sp=el("span",null,"Titres pour enfants seulement");const pt=el("small","","Comme le profil Enfants : dessins animés et films familiaux");sp.appendChild(pt);
  const enf=el("input");enf.type="checkbox";enf.setAttribute("role","switch");cas.append(sp,enf);
  const bts=el("div","pf-bts");const ok=el("button","pf-ok-bt","Créer l'invité");ok.type="submit";bts.appendChild(ok);
  const note=el("p","pf-note2","L'invité peut regarder et lancer sur la télé. Il ne peut ni demander, ni régler, ni garder. Ses choix ne changent pas les suggestions. Il disparaît tout seul à la fin.");
  form.append(l1,nom,l2,h,cas,bts,note);c.appendChild(form);
  form.onsubmit=async e=>{e.preventDefault();ok.disabled=true;const r=await creer({nom:nom.value.trim(),heures:Number(h.value),filtre:enf.checked?"enfants":"parent"});
    dire(r.message||(r.ok?"Fait.":"Échec"));ok.disabled=false;if(r.ok){f.close();if(window.profilsRecharger)await window.profilsRecharger();retour()}};
  if(!f.open)f.showModal();
}
async function feuilleListe(){
  const d=await lire();const f=window.designFeuille("pf-invites","Invités");const c=f.querySelector(".d-feuille-c");c.textContent="";
  if(!d||!d.ok){c.appendChild(el("p","pf-note2","Les invités se gèrent depuis un profil adulte."));if(!f.open)f.showModal();return}
  const L=el("div","d-liste");
  (d.invites||[]).forEach(x=>{const b=el("div","pf-ligne");const s=el("span","pf-lib",x.nom||"Invité");s.appendChild(el("small",null,"Encore "+reste(x.reste_s)+(x.filtre==="enfants"?" · titres pour enfants":"")));b.appendChild(s);L.appendChild(b)});
  if(!(d.invites||[]).length)L.appendChild(el("p","pf-note2","Aucun invité pour le moment."));
  const n=el("button","pf-ligne");n.type="button";n.appendChild(el("span","pf-lib","Inviter quelqu'un"));n.onclick=()=>{f.close();setTimeout(()=>feuilleNouveau(feuilleListe),60)};L.appendChild(n);
  c.appendChild(L);if(!f.open)f.showModal();
}
/* le bouton s'ajoute à la feuille « Profils » (profils.js la redessine : on le remet quand il manque) ; une ligne d'invité ouvre la liste */
function greffer(){
  const dlg=document.getElementById("pf-gerer");if(!dlg)return;const c=dlg.querySelector(".d-feuille-c");if(!c||c.querySelector("[data-iv]"))return;
  const l=c.querySelector(".d-liste");if(!l)return;
  c.querySelectorAll('[data-ed^="inv-"] small').forEach(s=>{s.textContent="Invité"});
  const b=el("button","pf-ligne","");b.type="button";b.dataset.iv="1";b.appendChild(el("span","pf-lib","Invités"));b.addEventListener("click",e=>{e.stopImmediatePropagation();dlg.close();setTimeout(feuilleListe,60)},true);
  l.after(b);
  if(!c.dataset.ivl){c.dataset.ivl="1";c.addEventListener("click",e=>{if(e.target.closest('[data-ed^="inv-"]')){e.stopImmediatePropagation();dlg.close();setTimeout(feuilleListe,60)}},true)}
}
new MutationObserver(greffer).observe(document.body||document.documentElement,{childList:true,subtree:true});
})();
