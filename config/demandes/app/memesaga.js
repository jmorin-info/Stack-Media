/* memesaga.js (pwa-suite-20261224, lot Recherche) : « Dans la même saga » sur toute fiche de film, possédé ou non (GET /w/meme-saga, lecture seule).
   Le rayon arrive après le reste de la fiche ; sans saga il n'y a ni rayon ni message. Un toucher ouvre la fiche du film ; rien n'est demandé d'ici. */
(function(){
const $=(s,r=document)=>r.querySelector(s);
const E=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const F=s=>E(s).replace(/ ([:;!?»])/g,"\u00a0$1").replace(/« /g,"«\u00a0");
const T=x=>typeof x==="string"?x:"";
const st=document.createElement("style");st.textContent=`
#ms-bloc{margin:24px 0 8px;min-width:0}
#ms-bloc h3{margin:0;font-size:16px;font-weight:600;line-height:1.3;color:var(--t1)}
#ms-bloc>p{margin:2px 0 12px;font-size:14px;line-height:1.4;color:var(--t2)}
.ms-l{display:flex;gap:12px;margin:0 -16px;padding:4px 16px 8px;overflow-x:auto;list-style:none;scrollbar-width:none;scroll-padding:0 16px;scroll-snap-type:x proximity}.ms-l::-webkit-scrollbar{display:none}
.ms-l li{flex:none;width:112px;scroll-snap-align:start}
.ms-c{display:block;width:100%;min-height:44px;padding:0;border:0;background:none;color:var(--t1);font:inherit;text-align:left;cursor:pointer;border-radius:8px}
.ms-c:focus-visible{outline:2px solid var(--laiton);outline-offset:3px}
.ms-i{display:grid;place-items:center;aspect-ratio:2/3;border-radius:8px;overflow:hidden;background:var(--s2);color:var(--t2);font-size:12px;line-height:1.4;text-align:center;padding:8px}
.ms-i:has(img){padding:0}
.ms-i img{width:100%;height:100%;object-fit:cover}
.ms-c[aria-current] .ms-i{outline:2px solid var(--laiton);outline-offset:2px}
.ms-c b{display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden;margin-top:8px;font-size:14px;font-weight:600;line-height:1.3}
.ms-c small{display:block;margin-top:2px;font-size:12px;line-height:1.4;color:var(--t2)}
`;document.head.appendChild(st);
const MEMO=new Map();let CLE="";
async function charger(){
  const O=window.optFiche&&window.optFiche(),f=$("#fiche"),o=O&&O.o;
  if(!f||!f.open||!o||o.type!=="movie"||!+o.tmdb||O.d&&O.d.refuse)return;
  const tm=+o.tmdb,enf=typeof profil!=="undefined"&&profil==="enfants",k=(enf?"e":"a")+tm,cle=window.ficheN+":"+k;
  if(CLE===cle&&$("#ms-bloc"))return;
  if(CLE===cle&&MEMO.has(k)===false)return;
  CLE=cle;let d=MEMO.get(k);
  if(!d||Date.now()-d.t>120000){
    try{const r=await fetch(`/w/meme-saga?tmdb=${tm}${enf?"&profil=enfants":""}`,{credentials:"same-origin"});const x=r.ok?await r.json():null;d={t:Date.now(),x}}catch(e){d={t:0,x:null}}
    MEMO.set(k,d);if(MEMO.size>40)MEMO.delete(MEMO.keys().next().value)}
  if(CLE!==cle||!f.open)return;
  const L=d.x&&Array.isArray(d.x.films)?d.x.films.filter(x=>x&&+x.tmdb):[],z=$("#f-corps .fiche-txt");
  if(L.length<2||!z)return;
  const a=$("#ms-bloc");if(a)a.remove();
  const b=document.createElement("section");b.id="ms-bloc";b.setAttribute("aria-labelledby","ms-t");
  b.innerHTML=`<h3 id="ms-t">Dans la même saga</h3><p>${F(T(d.x.nom)||"Saga")} · ${L.length} films</p><ul class="ms-l">${L.map(x=>{const c=garder({type:"movie",tmdb:+x.tmdb,titre:T(x.titre),annee:x.annee,poster:T(x.poster),_m:"saga"});
    return `<li><button type="button" class="ms-c" ${x.ici?'aria-current="true"':`data-a="fiche" data-k="${E(c)}"`}><span class="ms-i">${/^https:\/\//.test(T(x.poster))?`<img src="${E(x.poster)}" alt="" loading="lazy">`:F(T(x.titre))}</span><b>${F(T(x.titre))}</b><small>${x.annee&&x.etat!=="avenir"?+x.annee+" · ":""}${x.ici?"Ce film · ":""}${F(T(x.etat_txt))}</small></button></li>`}).join("")}</ul>`;
  const g=$(".gerer",z);if(g)g.before(b);else z.append(b);
  const ici=$('[aria-current]',b),l=$(".ms-l",b);if(ici&&l)l.scrollLeft=Math.max(0,ici.parentElement.offsetLeft-l.offsetLeft-60);
}
{const prev=window.ficheReplisApres;window.ficheReplisApres=function(){if(prev)prev();charger().catch(()=>{})}}
{const f=$("#fiche");if(f)f.addEventListener("close",()=>{CLE=""})}
})();
