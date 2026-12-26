// pwa-suite-20261224 : cache demandes-v78 (affichage moderne : accueil, fiche ; course réseau/copie ; TheTVDB en cache)
// pwa-suite-20261224 : cache demandes-v30 (revues design et fluidité : contrastes, fiche en échec, vidéo de la une bornée ; le serveur suffixe désormais le nom de l'empreinte de la page)
// pwa-suite-20261224 (lot A) : cache demandes-v56 (serie.js : fiche d'une série, qualité par saison)
// pwa-suite-20261224 : cache demandes-v29 (récap « Ton année » : recap.js ; affiche.js : À la une vivante, logos ; feuilles de confirmation partout ; écran « Accueil »)
// pwa-suite-20261224 : cache demandes-v28 (profils du foyer : profils.js ; fiche à demander en une phrase ; un seul compteur de saison ; Bilan par profil)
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
const CACHE = "demandes-v78", IMG = "demandes-img-v1", MAX_IMG = 400;
// pwa-suite-20261224 lot À voir ensemble : ensemble.js (proposer un titre à l'autre adulte, réponse, liste commune, « Ce soir » à deux)
// pwa-suite-20261224 lot Ce soir : ce_soir.js (« Ce soir », équipe et même réalisateur sur la fiche), collec.js (rayons montés au défilement, retour)
// pwa-suite-20261224 lot Demandes : demandes.js (groupes, frise d'étapes, état vide)
// pwa-suite-20261224 lot Épisode et santé : sante.js (« Santé de la médiathèque »), fiche d'un épisode (serie.js)
// pwa-suite-20261224 lot Santé 2 (demandes-v78) : sante.js v2 (cartes touchables, détail films, séries, langues)
// pwa-suite-20261224 lot Recherche : memesaga.js (« Dans la même saga »), fiche ouverte sur la bonne saison
// pwa-suite-20261224 lot Déjà vu : dejavu.js (cases à cocher sur une saga)
// pwa-suite-20261224 lot Goûts : gestes.js (« Pas pour moi », « Tes goûts »)
// pwa-suite-20261224 lot Notifications : notifs.js (cloche, centre, « Cette nuit »), push.js ; gestionnaires push et notificationclick en fin de fichier
// pwa-suite-20261224 lot Accueil : accueil.js (la une 5:6, Reprendre, Nouveau chez toi, Pour toi avec raison, Collections, profil Enfants)
// pwa-suite-20261224 lot 2 : Sorties (sorties.js : agenda, mois, nouveau chez toi, abonnement à l'agenda)
// pwa-suite-20261224 lot 1 : barre du bas à cinq entrées, Médiathèque, Demandes sous Plus (navigation.js)
// pwa-suite-20261224 lot Versions : versions_ici.js (« Tes versions » : choisir entre les fichiers déjà présents)
// pwa-suite-20261224 lot « Mes disques » : mes_disques.js (copies de ses propres disques déposées sur la station)
// pwa-suite-20261224 lot V : écarts de « Versions et qualité » (ECARTS.md), aucun nom d'outil à l'écran
const COQUE = ["/", "/manifest.webmanifest", "/icon-192.png"];
self.addEventListener("install", e => { e.waitUntil(caches.open(CACHE).then(c => c.addAll(COQUE)).catch(() => {})); self.skipWaiting(); });
self.addEventListener("activate", e => e.waitUntil(caches.keys().then(k => Promise.all(k.filter(n => n !== CACHE && n !== IMG).map(n => caches.delete(n)))).then(() => self.clients.claim())));
let elagage = null;
function elaguer() {     // revue fluidité (19) : une fois par lot d'images, pas à chaque image
  if (elagage) return;
  elagage = setTimeout(async () => { elagage = null; const c = await caches.open(IMG), k = await c.keys(); for (let i = 0; i < k.length - MAX_IMG; i++) await c.delete(k[i]); }, 5000);
}
self.addEventListener("fetch", e => {
  const r = e.request, u = new URL(r.url);
  if (r.method !== "GET") return;
  if (u.origin === location.origin && /^\/(w|a|api)\//.test(u.pathname)) return;   // pwa-telechargement-20261222 : téléchargements (pièces jointes de plusieurs Go) et API : jamais interceptés
  if (r.mode === "navigate") {
    // revue fluidité (10) : course réseau contre copie ; la copie sert si le réseau n'a rien rendu en 2,8 s (ou a échoué)
    const reseau = fetch(r).then(rep => {
      if (rep.ok && u.pathname === "/") { const c = rep.clone(); caches.open(CACHE).then(x => x.put("/", c)).catch(() => {}); }
      return rep;
    });
    e.respondWith(new Promise(ok => {
      let fini = false;
      const copie = () => caches.match("/").then(c => { if (c && !fini) { fini = true; ok(c); } return c; });
      const t = setTimeout(copie, 2800);
      reseau.then(rep => { clearTimeout(t); if (!fini) { fini = true; ok(rep); } })
            .catch(() => { clearTimeout(t); copie().then(c => { if (!fini) { fini = true; ok(c || Response.error()); } }); });
    }));
    return;
  }
  if (u.origin === location.origin && /^\/w\/img\/[a-z]+-\d+[a-z0-9-]*\.webp$/.test(u.pathname)) {   // lot Accueil : images locales (affiches, paysages, logos) : cache d'abord, rafraîchissement discret (le serveur valide par ETag)
    e.respondWith(caches.open(IMG).then(c => c.match(r).then(h => {
      const reseau = fetch(r).then(rep => { if (rep && rep.ok) { c.put(r, rep.clone()).then(elaguer).catch(() => {}); } return rep; }).catch(() => h || Response.error());
      return h || reseau;
    })).catch(() => Response.error()));
    return;
  }
  if (u.hostname === "image.tmdb.org" || u.hostname === "artworks.thetvdb.com") {      // affiches : cache d'abord (TheTVDB aussi : revue fluidité 19)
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
// push-20261225 : notifications de l'application. Le message arrive chiffré, le navigateur le déchiffre ; il porte un titre court, une phrase,
// l'adresse à ouvrir dans l'application et le nombre de non lus (forme « web_push 8030 » : un iPhone récent l'affiche sans passer ici).
// Une notification est TOUJOURS affichée, même si le message est illisible : un message muet ferait retirer l'abonnement par le téléphone.
self.addEventListener("push", e => {
  let n = {};
  try { n = (e.data ? e.data.json() : {}).notification || {}; } catch (x) {}
  const lien = typeof n.navigate === "string" && n.navigate.startsWith(location.origin + "/") ? n.navigate : location.origin + "/";
  const taches = [self.registration.showNotification(n.title || "Médiathèque", { body: n.body || "Du nouveau dans ta médiathèque.", tag: n.tag || undefined, lang: "fr", icon: "/icon-192.png", data: { lien } })];
  const p = Number(n.app_badge);
  if (n.app_badge != null && Number.isFinite(p) && self.navigator && navigator.setAppBadge) taches.push((p > 0 ? navigator.setAppBadge(p) : navigator.clearAppBadge()).catch(() => {}));
  e.waitUntil(Promise.all(taches));
});
self.addEventListener("notificationclick", e => {
  e.notification.close();
  const lien = (e.notification.data && e.notification.data.lien) || location.origin + "/", ancre = new URL(lien).hash;
  e.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then(cs => {
    const c = cs.find(x => new URL(x.url).origin === location.origin);
    if (!c) return self.clients.openWindow(lien);
    if (ancre) c.postMessage({ push: "ouvrir", lien: ancre });
    return c.focus();
  }));
});
