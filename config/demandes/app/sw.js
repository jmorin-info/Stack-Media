// 02/01/2027 (v1.0.2) : cache demandes-v103 : note et arrivée du fichier, versions sur le disque comparées (qualite_page.js v1, fiche_claire.js v5), note de santé, « Préparer la séance », « À garder ? » (sante_seance.js v1), télécommande (remote.js v9), invités et assistant
// chaine-page-20261228 : cache demandes-v94 (rangement bloqué dit avec sa raison : demandes.js v3, design.js v39 ; « La chaîne » dans le Bilan : chaine.js v1, /w/chaine)
// 27/12 (intégration session-page, branche pwa/vague34 : vague 3, vague 4 « Prochains épisodes » et « Ton fichier », « Précédemment dans… », correctifs « Plus tard », garder, bande-annonce, Sintel, remédiations titre d'origine et « Ne plus attendre ») : cache demandes-v90 (un seul cran au-dessus de main, déjà en v89)
// 27/12 (vague 3 : corrections de l'audit, épisodes et sagas en français, « Choisir ensemble » notifié, « Où en es-tu ? », taille du texte, « Pas prêt pour ce soir », hors ligne de la fiche et de la médiathèque, second paquet et minuteur commun, suppression sans verrou de la box) : cache demandes-v89
// 26/12 (agents session-page, vague 2 : progression disque et téléphone, signaler, notifications, voix, Salon, Ce soir, sagas complètes, soirée à deux, Ton mois, heures des enfants) : cache demandes-v88
// 26/12 (progression des demandes) : cache demandes-v86 : barre, pourcentage et temps restant juste après « Demander », dans Plus › Demandes (détail par saison) et sur le rappel de l'accueil (progression.js v2, demandes.js v2, options.js v20, design.js v34 ; /w/progression?ids=…)
// audits-20261227 (posé par-dessus la vague 2 de session-page, cache demandes-v89) : cache demandes-v86 (page.html : titre d'origine sur la fiche ; design.js v34 : barre du bas dans l'ordre du document ; remote.js v6 : « Box : … », « Vol − / Vol + » ;
//   accueil.js v5 : titres des paysages lisibles ; images tierces dans leur propre cache, demandes-img-tiers-v1, 200 au plus)
//   Effet assumé (reprise après contre-vérification) : les affiches TMDb / TheTVDB déjà rangées dans demandes-img-v1 ne sont plus lues (on cherche dans
//   demandes-img-tiers-v1, vide au départ) et partent au premier élagage du cache local ; hors ligne juste après la mise à jour, elles manquent une fois.
// 26/12 (agents session-page : progression, santé des fichiers, vient de sortir, remise en état, décisions, profils, sagas, suivi) : cache demandes-v85 : progression.js (arrivée en cours sur la fiche, par film, saison et épisode ; /w/progression)
// fleche-20261226 : cache demandes-v84 (design.js v33 : en fin de rangée, la dernière carte s'arrête avant la flèche → ; plus de bouton de note sous la flèche)
// vague 3, lot 4 (26/12) : cache demandes-v83 (page.html : édition et langue du film possédé sous le titre, affichage seul)
// vague 3, lot 12 (26/12) : cache demandes-v82 (options.js v19, vus.js v9, design.js v32 : « S1 · É2 » lu partout ; lien du Bilan à 44 px ; anciennes versions des scripts retirées du cache)
// vague 3, lot 3 (26/12) : cache demandes-v81 (serie.js v4 : format d'image d'origine des animés, source derrière un (i))
// lot A 26/12 : cache demandes-v80 (constante CACHE ; v79 n'existait qu'en commentaire) : copies hors ligne bornées, Collections relues, notifications et « Ce soir » hors ligne, Bilan replié, retour au premier plan limité
// pwa-suite-20261224 : cache demandes-v79 (affichage moderne : accueil, fiche ; course réseau/copie ; TheTVDB en cache)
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
// vague 3, lot 5 (26/12) : le cache « donnees-v1 » (copies des listes et des fiches, rempli par la page) survit aux poses
// 28/12 (session-page) : correctifs du parcours (3562506) — « Pas pour moi », recherche, profil Enfants ; design v38, garder v9, gestes v2, vus v11
// 28/12 (pertinence-20261228) : cache demandes-v93 (page.html : mots laissés de côté dits sous une recherche par phrase)
// 28/12 (session-moonlight, poids du premier paquet) : cache demandes-v95 (design.js v40, design_suite.js v2, bouchons.js v2 ; prochains.js, precedemment.js, fiche_claire.js v2 au second paquet ; page.html : pastille « Époque » et choix du mois du Bilan ronds en WebKit)
// 29/12 (session-page, coupure, posée à 01:36) : cache demandes-v97 (apercu.js retiré de page.html : retour à l'aperçu de la v95)
// 29/12 (session-page, vague 6) : cache demandes-v98 (seconde passe du style Verre ; textes du Trident : trident.py, design.js, design_suite.js, demandes.js ; Enfants : Nouveau et Collections à l'accueil ; identifiants de session retirés des commentaires, ?v= des 8 scripts touchés)
// 29/12 (session-page) : cache demandes-v99 (hauteur du Bilan : « Ton visionnage » replié avec résumé dans page.html, cartes de la rétrospective au-delà de six derrière « Voir les N autres cartes » ; retro.js v9)
// 28/12 (session-moonlight, seconde passe du style Verre, après la vague 5 en v96) : cache demandes-v97 (page.html seul : bloc #verre-20261228 ; aucun script changé)
// 29/12 (session-page) : cache demandes-v99 (bouton « Fusionner » du Trident dans la feuille de la demande : design.js v43, demandes.js v5 ; POST /w/trident/fusion, trident_fusion.py ; invisible tant que l'unité de la station n'est pas installée)
// 29/12 (session-page, vague 7) : cache demandes-v100 (bouton « Fusionner » du Trident et hauteur du Bilan réunis ; notifs.js v5 : 0 écriture au repos)
// 29/12 (session-page) : cache demandes-v100 aussi pour le correctif de l'appui simple (message de résultat au-dessus des feuilles ; Garder, versions et bouchons ne sortent plus en silence)
// 30/12 (session-page, v101) : cache demandes-v101 (revue serveur : CSP à empreintes, arte.js v3 ; revue client ; rien au repos : affiche 11, ensemble 5, heures_enfants 2, mes_disques 4, remote 8, salon 2, tv 12, tvlg 3 ; parcours du 27/12 ; design.js v44)
// 31/12 (fiches, choix du propriétaire) : cache demandes-v102 (page.html : fiches film et série en Verre ; fiche_claire.js v4)
// 02/01/2027 (session-page) : cache demandes-v104 (idées d'ergonomie I2 en Verre, I3, I5, I6, I7, grand écran : design.js v45, navigation.js v8, profils.js v2, page.html ; univers étendus et vrai FEL : collec.js v8)
// 02/01/2027 (designs) : cache demandes-v105 (page.html : écrans épurés et verre liquide, Verre seul ; aucun script modifié)
const CACHE = "demandes-v105", IMG = "demandes-img-v1", MAX_IMG = 400, IMG_T = "demandes-img-tiers-v1", MAX_TIERS = 200;   // audits-20261227 : images locales et tierces, chacune son cache et son plafond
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
// audit 26/12 : la coque comprend les scripts de CETTE page (adresses à empreinte lues dans la page elle-même). Sans eux, l'ancien cache étant effacé à
// l'activation, la première ouverture hors ligne après une mise à jour montrait la page brute. Échec : l'installation est abandonnée, l'ancienne version reste.
// revue client 29/12 (n° 4) : une adresse « /x.js?v=<empreinte> » est un contenu figé. Le serveur peut rendre un autre contenu sous une ancienne
// empreinte (mise en service entre deux lectures) : rien n'est rangé sans que l'empreinte des octets reçus soit la bonne (SHA-1, 10 premiers
// caractères, comme empreinte() du serveur) ; une adresse rangée n'est plus jamais remplacée ; la copie de « / » ne change qu'avec tous ses scripts.
const SCRIPTS_PAGE = /src="(\/[a-z_]+\.js\?v=[0-9a-f]+)"/g;
const versionDe = u => u.origin === location.origin && /^\/[a-z_]+\.js$/.test(u.pathname) && /^\?v=[0-9a-f]{10}$/.test(u.search) ? u.search.slice(3) : "";
async function empreinteOk(rep, v) {
  if (!rep || !rep.ok) return false;
  if (!/^[0-9a-f]{10}$/.test(v || "")) return true;   // version écrite à la main (page non réécrite) : rien à vérifier, comportement d'avant
  const h = new Uint8Array(await crypto.subtle.digest("SHA-1", await rep.clone().arrayBuffer()));
  return Array.from(h, x => x.toString(16).padStart(2, "0")).join("").slice(0, 10) === v;
}
async function rangerScript(c, s) {
  if (await c.match(s)) return true;
  const rep = await fetch(s);
  if (!(await empreinteOk(rep, new URL(s, location.origin).searchParams.get("v")))) return false;
  await c.put(s, rep);
  return true;
}
async function rangerPage(c, rep) {   // la page et ses scripts vont ensemble ; un script manquant ou faux : l'ancienne copie de « / » reste
  const scripts = [...new Set([...(await rep.clone().text()).matchAll(SCRIPTS_PAGE)].map(m => m[1]))];
  for (const s of scripts) if (!(await rangerScript(c, s))) return false;
  await c.put("/", rep);
  for (const s of scripts) await retirerAnciennes(c, new URL(s, location.origin));
  return true;
}
async function installer() {
  const rep = await fetch("/", { cache: "no-cache" });
  if (!rep.ok) throw new Error("page " + rep.status);
  const c = await caches.open(CACHE);
  await c.addAll(COQUE.filter(u => u !== "/"));
  if (!(await rangerPage(c, rep))) throw new Error("scripts de la page");
  await self.skipWaiting();
}
self.addEventListener("install", e => e.waitUntil(installer()));
self.addEventListener("activate", e => e.waitUntil(caches.keys().then(k => Promise.all(k.filter(n => n !== CACHE && n !== IMG && n !== IMG_T && !n.startsWith("donnees-")).map(n => caches.delete(n)))).then(() => self.clients.claim())));
// vague 3, lot 12 (audit A 11) : une nouvelle version d'un script (autre ?v=) remplace l'ancienne au lieu de s'y ajouter
async function retirerAnciennes(c, u) {
  if (!u.search) return;
  for (const k of await c.keys()) { const x = new URL(k.url); if (x.origin === u.origin && x.pathname === u.pathname && x.search !== u.search) await c.delete(k); }
}
const elagage = {};
function elaguer(nom, max) {     // revue fluidité (19) : une fois par lot d'images, pas à chaque image
  if (elagage[nom]) return;
  elagage[nom] = setTimeout(async () => {
    elagage[nom] = null;
    const c = await caches.open(nom);
    let k = await c.keys();
    if (nom === IMG) {   // audits-20261227 : les affiches tierces rangées ici avant la séparation partent d'abord (elles vivent désormais dans IMG_T)
      for (const x of k) if (new URL(x.url).origin !== location.origin) await c.delete(x);
      k = await c.keys();
    }
    for (let i = 0; i < k.length - max; i++) await c.delete(k[i]);
  }, 5000);
}
self.addEventListener("fetch", e => {
  const r = e.request, u = new URL(r.url);
  if (r.method !== "GET") return;
  const image = u.origin === location.origin && /^\/w\/img\/[a-z]+-\d+[a-z0-9-]*\.webp$/.test(u.pathname);   // audit 26/12 : testée AVANT l'exclusion de /w/, qui rendait la règle des images locales inatteignable
  if (!image && u.origin === location.origin && /^\/(w|a|api)\//.test(u.pathname)) return;   // pwa-telechargement-20261222 : téléchargements (pièces jointes de plusieurs Go) et API : jamais interceptés
  if (r.mode === "navigate") {
    // revue fluidité (10) : course réseau contre copie ; la copie sert si le réseau n'a rien rendu en 2,8 s (ou a échoué)
    const reseau = fetch(r);
    e.waitUntil(reseau.then(rep => { if (rep.ok && u.pathname === "/") return caches.open(CACHE).then(x => rangerPage(x, rep.clone())); }).catch(() => {}));
    e.respondWith(new Promise(ok => {
      let fini = false;
      const copie = () => caches.match("/").then(c => { if (c && !fini) { fini = true; ok(c); } return c; });
      const t = setTimeout(copie, 2800);
      reseau.then(rep => {
        clearTimeout(t);
        if (fini) return;
        // revue client 29/12 (n° 10) : 5xx rapide (serveur en redémarrage derrière la porte) : la copie de la page d'abord, s'il y en a une
        if (rep.status >= 500) return caches.match("/").then(c => { if (!fini) { fini = true; ok(c || rep); } }, () => { if (!fini) { fini = true; ok(rep); } });
        fini = true; ok(rep);
      }).catch(() => { clearTimeout(t); copie().then(c => { if (!fini) { fini = true; ok(c || Response.error()); } }); });
    }));
    return;
  }
  if (image) {   // lot Accueil : images locales (affiches, paysages, logos) : cache d'abord, rafraîchissement discret (le serveur valide par ETag)
    e.respondWith(caches.open(IMG).then(c => c.match(r).then(h => {
      const reseau = fetch(r).then(rep => { if (rep && rep.ok) { c.put(r, rep.clone()).then(() => elaguer(IMG, MAX_IMG)).catch(() => {}); } return rep; }).catch(() => h || Response.error());
      return h || reseau;
    })).catch(() => Response.error()));
    return;
  }
  if (u.hostname === "image.tmdb.org" || u.hostname === "artworks.thetvdb.com") {      // affiches : cache d'abord (TheTVDB aussi : revue fluidité 19)
    // revue client 29/12 (n° 21) : lues en CORS (les deux sites répondent « Access-Control-Allow-Origin: * ») pour voir le statut : seules les réponses
    // 200 sont rangées. Une copie opaque d'avant (statut illisible, 404 possible) est servie une dernière fois puis revérifiée, remplacée ou retirée.
    // CORS refusé ou réseau coupé : la requête de la page telle quelle, rien n'est rangé.
    e.respondWith(caches.open(IMG_T).then(c => c.match(r).then(h => {   // audits-20261227 : cache à part, plafond propre (n'évince plus les images locales)
      if (h && h.type !== "opaque") return h;
      const reseau = fetch(r.url, { mode: "cors", credentials: "omit" }).then(rep => {
        if (rep.ok) { c.put(r, rep.clone()).then(() => elaguer(IMG_T, MAX_TIERS)).catch(() => {}); }
        else if (h) { c.delete(r).catch(() => {}); }
        return rep;
      }, () => h || fetch(r));
      if (h) { e.waitUntil(reseau.catch(() => {})); return h; }
      return reseau;
    })).catch(() => Response.error()));
    return;
  }
  const v = versionDe(u);
  if (v) {   // revue client 29/12 (n° 4) : script à empreinte : cache d'abord, sans rafraîchissement ; rangé seulement si les octets ont cette empreinte
    e.respondWith(caches.open(CACHE).then(c => c.match(r).then(h => h || fetch(r).then(rep => {
      const a = rep.clone();
      e.waitUntil(empreinteOk(a, v).then(bon => bon ? c.put(r, a) : null).catch(() => {}));
      return rep;
    }))).catch(() => fetch(r)));
    return;
  }
  if (u.origin === location.origin && (/\.(js|png|webmanifest)$/.test(u.pathname))) {   // coque : cache puis rafraîchissement discret
    e.respondWith(caches.open(CACHE).then(c => c.match(r, { ignoreSearch: false }).then(h => {
      const reseau = fetch(r).then(rep => { if (rep.ok) c.put(r, rep.clone()).then(() => retirerAnciennes(c, u)).catch(() => {}); return rep; }).catch(() => h || Response.error());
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
