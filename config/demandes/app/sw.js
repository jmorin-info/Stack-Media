// pwa-design-20261223b : cache demandes-v27 (lot F : fiche à un bouton principal, Plus d'options, feuille de confirmation, une seule aide ; v24 : design.js : rangées, À la une, fiche, Pour toi, recherche, suivi des demandes ; manifeste : raccourcis)
// pwa-qualite-20261223 : cache demandes-v23 (v22 pendant la passe ; design.js : pile d'historique, fond figé sous les feuilles, images à la bonne taille, aide ; vus.js : Mes notes ; mobile.js : « version allégée »)
// pwa-flux-20261223 : cache demandes-v21 (mobile.js : arrêt ciblé du flux « Regarder ici » ; original en premier, version allégée sous « Autres choix »)
// design-20261222 correctif : cache demandes-v20 (Plus › Gardés et Bilan)
// design-20261222 D9 : cache demandes-v19 (tablette et ordinateur)
// design-20261222 D8 : cache demandes-v18 (thèmes clair, sombre, automatique)
// design-20261222 : cache demandes-v17 (sous-titres FR absents signalés ; Garder sur le disque : séries du Trident)
// design-20261222 D4 correctif : cache demandes-v16 (boucle d’observateurs sur les épisodes)
// design-20261222 D6 : cache demandes-v15 (autres vues, Comment faire…)
// design-20261222 D5 : cache demandes-v14 (télécommande)
// design-20261222 D4 : cache demandes-v13 (épisodes ; vus.js : menu « … » unique)
// design-20261222 D3 : cache demandes-v12 (fiche ; options.js : vocabulaire « Demander »)
// design-20261222 D2 : cache demandes-v11 (navigation, en-tête, recherche, accueil)
// design-20261222 D1 : cache demandes-v10 (design.js ajouté, page.html modifiée)
// pwa-bugs-20261222 : cache demandes-v9 (page.html, options.js, mobile.js, tv.js, notes.js, assistant.js modifiés : chasse aux bugs)
// Service worker (pwa-20261222) : réseau d'abord pour la page ; scripts et icônes servis depuis le cache puis rafraîchis ;
// affiches TMDb gardées (200 au plus) pour une ouverture instantanée et hors ligne. Aucune donnée (API /w/*, /api/*, /a/*) n'est jamais mise en cache ici
// (la page garde elle-même le dernier état lisible dans localStorage, pour le mode « hors ligne »).
const CACHE = "demandes-v27", IMG = "demandes-img-v1", MAX_IMG = 200;
const COQUE = ["/", "/manifest.webmanifest", "/icon-192.png"];
self.addEventListener("install", e => { e.waitUntil(caches.open(CACHE).then(c => c.addAll(COQUE)).catch(() => {})); self.skipWaiting(); });
self.addEventListener("activate", e => e.waitUntil(caches.keys().then(k => Promise.all(k.filter(n => n !== CACHE && n !== IMG).map(n => caches.delete(n)))).then(() => self.clients.claim())));
async function elaguer() {
  const c = await caches.open(IMG), k = await c.keys();
  for (let i = 0; i < k.length - MAX_IMG; i++) await c.delete(k[i]);
}
self.addEventListener("fetch", e => {
  const r = e.request, u = new URL(r.url);
  if (r.method !== "GET") return;
  if (u.origin === location.origin && /^\/(w|a|api)\//.test(u.pathname)) return;   // pwa-telechargement-20261222 : téléchargements (pièces jointes de plusieurs Go) et API : jamais interceptés
  if (r.mode === "navigate") {
    e.respondWith(fetch(r).then(rep => {
      if (rep.ok && u.pathname === "/") { const c = rep.clone(); caches.open(CACHE).then(x => x.put("/", c)).catch(() => {}); }
      return rep;
    }).catch(() => caches.match("/").then(c => c || Response.error())));
    return;
  }
  if (u.hostname === "image.tmdb.org") {      // affiches : cache d'abord
    e.respondWith(caches.open(IMG).then(c => c.match(r).then(h => h || fetch(r).then(rep => {
      if (rep && (rep.ok || rep.type === "opaque")) { c.put(r, rep.clone()).then(elaguer).catch(() => {}); }
      return rep;
    }))).catch(() => Response.error()));
    return;
  }
  if (u.origin === location.origin && (/\.(js|png|webmanifest)$/.test(u.pathname))) {   // coque : cache puis rafraîchissement discret
    e.respondWith(caches.open(CACHE).then(c => c.match(r, { ignoreSearch: false }).then(h => {
      const reseau = fetch(r).then(rep => { if (rep.ok) c.put(r, rep.clone()); return rep; }).catch(() => h || Response.error());
      return h || reseau;
    })));
  }
});
