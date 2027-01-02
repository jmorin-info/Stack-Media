// pistes-titre-js-test.js : page de « Langue et sous-titres » (pistes_titre.js), sous node, FAUX DOM et FAUX réseau : aucune requête réelle, aucun navigateur.
// Usage : node pistes-titre-js-test.js <pistes_titre.js>
"use strict";
const fs = require("fs"), vm = require("vm");
const SRC = fs.readFileSync(process.argv[2], "utf8");
let ok = 0, ko = 0;
const verif = (nom, c, info) => { if (c) ok++; else { ko++; console.log("ÉCHEC", nom, info === undefined ? "" : JSON.stringify(info).slice(0, 300)); } };

function monde(o) {
  const w = { opts: o, reqs: [], msgs: [], fiche: null };
  const el = (tag) => { const e = { tag, dataset: {}, children: [], innerHTML: "", id: "", className: "", textContent: "", parentNode: null, listeners: {},
    addEventListener(n, f) { this.listeners[n] = f; }, remove() { if (this.parentNode) { this.parentNode.children = this.parentNode.children.filter(x => x !== this); this.parentNode = null; } },
    appendChild(x) { x.parentNode = this; this.children.push(x); return x; },
    querySelector(s) { return s === ".d-val" ? (this._val || (this._val = { textContent: "" })) : null; } };
    Object.defineProperty(e, "textContent", { get() { return this._t || ""; }, set(v) { this._t = v; } });
    return e; };
  const corps = el("div"); w.corps = corps; corps.id = "d-corps";
  const styles = [];
  const doc = {
    body: { classList: { contains: c => o.enfants && c === "enfants" } },
    head: { appendChild: x => styles.push(x) },
    createElement: el,
    getElementById: id => (id === "pt-ligne" ? corps.children.find(x => x.id === "pt-ligne") || null : id === "f-corps" ? null : null),
    querySelector: s => (s === "#d-plus-opt .d-corps" ? (o.repli === false ? null : corps) : s === "#fiche" ? { open: o.ouverte !== false } : s === "#f-corps" ? null : s.startsWith("#sg-feuille") ? w.sg || null : null),
  };
  const feuille = () => { const c = { innerHTML: "", onclick: null, querySelector: () => null }; const f = { querySelector: () => c, showModal() { w.ouvertes++; }, close() { w.fermees++; } }; w.c = c; w.f = f; return f; };
  w.ouvertes = 0; w.fermees = 0;
  const ctx = { document: doc, console, setTimeout, clearTimeout, MutationObserver: function () { this.observe = () => {}; },
    profil: o.enfants ? "enfants" : "parent", msg: (t, s) => w.msgs.push([t, s]),
    fetch: async (u, opt) => { w.reqs.push([opt && opt.method || "GET", u, opt && opt.body ? JSON.parse(opt.body) : null]);
      const r = o.reponse ? o.reponse(u, opt) : { ok: true }; if (r === "panne") throw new Error("réseau"); return { json: async () => r }; } };
  ctx.window = ctx; ctx.designFeuille = () => feuille(); ctx.optFiche = () => w.fiche;
  if (o.signaler) ctx.signalerProbleme = c => { w.signale = c; };
  if (o.avant) { w.fiche = o.avant; ctx.derniereFiche = Object.assign({ titre: "Titre d'essai", code: "bib" }, o.avant.o); }   // fiche ouverte AVANT le second paquet (lien direct, notification)
  vm.createContext(ctx); vm.runInContext(SRC, ctx);
  w.ctx = ctx; w.styles = styles;
  return w;
}
const FILM = (langues, st, present = true) => ({ o: { type: "movie", tmdb: 603 }, d: { telecharger: { present, fichier: { langues, sous_titres: st } } } });
const SERIE = () => ({ o: { type: "tv", tmdb: 1399 }, d: { episodes: [{ fichier: { langues: "fre/eng", sous_titres: ["fre"] } }, { e: 2 }, { fichier: { langues: "jpn", sous_titres: ["eng", "por"] } }] } });
const ouvrirFiche = (w, o, info) => { w.fiche = o; w.ctx.apresFiche(Object.assign({ type: o.o.type, tmdb: o.o.tmdb, titre: "Titre d'essai", code: "bib" }, info || {})); };
const attendre = () => new Promise(r => setImmediate(r));

(async () => {
  // ---- fonctions pures
  let w = monde({}); const PT = w.ctx.pistesTitre;
  verif("codes : trois lettres, noms, doublons, ordre fixe", JSON.stringify(PT.codes("eng/fre/eng, Japanese, por")) === '["fr","en","ja"]', PT.codes("eng/fre/eng, Japanese, por"));
  verif("codes : liste, vide, nul", JSON.stringify(PT.codes(["spa", "ger"])) === '["es","de"]' && PT.codes("").length === 0 && PT.codes(null).length === 0);
  verif("dit : Automatique", PT.dit(null) === "Automatique" && PT.dit({ audio: null, st: null }) === "Automatique");
  verif("dit : langue et sous-titres", PT.dit({ audio: "en", st: "fr" }) === "Anglais, sous-titres français", PT.dit({ audio: "en", st: "fr" }));
  verif("dit : sans sous-titres", PT.dit({ audio: null, st: "off" }) === "sans sous-titres");
  verif("pistesDe film présent", JSON.stringify(PT.pistesDe(FILM("fre/eng", ["eng", "fre"]))) === '{"audio":["fr","en"],"st":["fr","en"]}');
  verif("pistesDe film absent : rien", PT.pistesDe(FILM("fre", [], false)) === null);
  verif("pistesDe série : réunion des épisodes présents", JSON.stringify(PT.pistesDe(SERIE())) === '{"audio":["fr","en","ja"],"st":["fr","en"]}', PT.pistesDe(SERIE()));

  // ---- la ligne dans « Plus d'options »
  w = monde({ reponse: (u) => (u.startsWith("/w/pistes-titre?") ? { ok: true, reglage: { audio: "en", st: "fr" } } : { ok: true }) });
  ouvrirFiche(w, FILM("fre/eng", ["fre"]));
  await attendre();
  const lg = w.corps.children.find(x => x.id === "pt-ligne");
  verif("film présent : la ligne est posée dans le repli", !!lg && lg.className.includes("d-ligne") && /Langue et sous-titres/.test(lg.innerHTML), lg && lg.innerHTML);
  verif("la ligne est un bouton réel (touche et lecteur d'écran)", lg && lg.type === "button");
  verif("le réglage retenu est lu une fois et dit sur la ligne", w.reqs.filter(r => r[0] === "GET").length === 1 && lg._val.textContent === "Anglais, sous-titres français", [w.reqs, lg._val]);
  const avant = w.reqs.length; w.ctx.pistesTitre.poser(); w.ctx.pistesTitre.poser();
  verif("rien au repos : reposer ne réécrit ni ne redemande", w.reqs.length === avant && w.corps.children.filter(x => x.id === "pt-ligne").length === 1);
  verif("aucun émoji dans le script", !/[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}]/u.test(SRC));
  verif("icône déjà présente (captions), pas d'icône nouvelle", /ic_\("captions"\)/.test(SRC) && !/<symbol/.test(SRC));
  verif("cibles de 44 px au moins", /min-height:52px/.test(SRC) && /min-height:48px/.test(SRC) && !/min-height:([0-3]\d|4[0-3])px/.test(SRC));
  verif("lecteur d'écran : groupes nommés et radios cochés", /role="radiogroup" aria-labelledby="pt-h1"/.test(SRC) && /role="radio" aria-checked=/.test(SRC));

  // ---- feuille : réglage posé, série, Automatique
  w.f = null; lg.listeners.click();
  verif("la feuille s'ouvre", w.ouvertes === 1 && /Langue/.test(w.c.innerHTML) && /Sous-titres/.test(w.c.innerHTML));
  verif("la feuille propose Automatique, les langues du fichier, Aucun", /data-v="">\s*<span class="d-lib">Automatique/.test(w.c.innerHTML) || (w.c.innerHTML.match(/Automatique/g) || []).length === 2);
  verif("la feuille ne propose pas ce que le fichier n'a pas", !/Japonais|Allemand/.test(w.c.innerHTML), w.c.innerHTML);
  verif("le réglage courant est coché", /aria-checked="true" data-pt="audio" data-v="en"/.test(w.c.innerHTML) && /aria-checked="true" data-pt="st" data-v="fr"/.test(w.c.innerHTML));
  verif("film : la ligne « Sous-titres décalés ? » est là", /Sous-titres décalés \?/.test(w.c.innerHTML) && /data-pt-decale/.test(w.c.innerHTML));
  verif("aucun nom technique à l'écran", !/TMDb|tmdb|JSON|Kodi|\.srt|API|audiostream/i.test(w.c.innerHTML), w.c.innerHTML);
  const clic = (sel) => ({ target: { closest: s => sel[s] || null } });
  w.reqs.length = 0;
  await w.c.onclick(clic({ "[data-pt]": { dataset: { pt: "audio", v: "fr" } } }));
  verif("un toucher enregistre pour ce titre", JSON.stringify(w.reqs[0]) === JSON.stringify(["POST", "/w/pistes-titre", { type: "movie", tmdb: 603, audio: "fr", st: "fr" }]), w.reqs);
  verif("message court après l'enregistrement", w.msgs.length === 1 && w.msgs[0][1] === "ok", w.msgs);
  verif("la ligne dit le nouveau réglage", lg._val.textContent === "Français, sous-titres français", lg._val.textContent);
  w.reqs.length = 0;
  await w.c.onclick(clic({ "[data-pt]": { dataset: { pt: "audio", v: "fr" } } }));
  verif("toucher le choix déjà fait : aucune requête", w.reqs.length === 0);
  await w.c.onclick(clic({ "[data-pt]": { dataset: { pt: "audio", v: "" } } }));
  await w.c.onclick(clic({ "[data-pt]": { dataset: { pt: "st", v: "" } } }));
  verif("retour à Automatique : les deux valeurs vides sont envoyées (le serveur efface)", JSON.stringify(w.reqs[1][2]) === '{"type":"movie","tmdb":603,"audio":"","st":""}', w.reqs);
  verif("la ligne redit Automatique", lg._val.textContent === "Automatique");

  // ---- échec d'enregistrement : rien ne change, message d'erreur simple
  w = monde({ reponse: (u, opt) => (opt && opt.method === "POST" ? { ok: false, message: "Pas enregistré pour l'instant : réessaie dans un moment." } : { ok: true, reglage: null }) });
  ouvrirFiche(w, FILM("fre/eng", ["eng"])); await attendre();
  w.corps.children.find(x => x.id === "pt-ligne").listeners.click();
  await w.c.onclick(clic({ "[data-pt]": { dataset: { pt: "audio", v: "en" } } }));
  verif("enregistrement refusé : message d'erreur, choix non coché", w.msgs[0][1] === "err" && !/aria-checked="true" data-pt="audio" data-v="en"/.test(w.c.innerHTML), [w.msgs]);
  w = monde({ reponse: (u, opt) => (opt && opt.method === "POST" ? "panne" : { ok: true, reglage: null }) });
  ouvrirFiche(w, FILM("fre/eng", ["eng"])); await attendre();
  w.corps.children.find(x => x.id === "pt-ligne").listeners.click();
  await w.c.onclick(clic({ "[data-pt]": { dataset: { pt: "audio", v: "en" } } }));
  verif("réseau coupé : message d'erreur, aucune exception", w.msgs.length === 1 && w.msgs[0][1] === "err");

  // ---- « Sous-titres décalés ? » : ouvre le signalement existant
  w = monde({ signaler: true, reponse: () => ({ ok: true, reglage: null }) });
  ouvrirFiche(w, FILM("fre", ["fre"])); await attendre();
  w.corps.children.find(x => x.id === "pt-ligne").listeners.click();
  let coche = 0; w.sg = { click() { coche++; } };
  await w.c.onclick(clic({ "[data-pt-decale]": {} }));
  verif("« Sous-titres décalés ? » ferme la feuille et ouvre le signalement existant", w.fermees === 1 && w.signale && w.signale.corps.type === "movie" && w.signale.corps.tmdb === 603, w.signale);
  verif("le choix « Sous-titres décalés » du signalement est déjà fait", coche === 1);
  w = monde({ reponse: () => ({ ok: true, reglage: null }) });   // signaler.js absent : aucune erreur
  ouvrirFiche(w, FILM("fre", ["fre"])); await attendre();
  w.corps.children.find(x => x.id === "pt-ligne").listeners.click();
  let plante = false; try { await w.c.onclick(clic({ "[data-pt-decale]": {} })); } catch (e) { plante = true; }
  verif("signalement absent : rien ne plante", !plante);

  // ---- série : un seul réglage, pas de ligne « décalés »
  w = monde({ reponse: () => ({ ok: true, reglage: null }) });
  ouvrirFiche(w, SERIE(), { type: "tv" }); await attendre();
  const ls = w.corps.children.find(x => x.id === "pt-ligne");
  verif("série possédée : la ligne est posée", !!ls);
  ls.listeners.click();
  verif("série : langues réunies de la saison", /Japonais/.test(w.c.innerHTML) && /Anglais/.test(w.c.innerHTML) && !/Coréen/.test(w.c.innerHTML));
  verif("série : dit que le réglage vaut pour toute la série", /tous les épisodes de la série/.test(w.c.innerHTML));
  verif("série : pas de ligne « Sous-titres décalés ? »", !/data-pt-decale/.test(w.c.innerHTML));
  w.reqs.length = 0; await w.c.onclick(clic({ "[data-pt]": { dataset: { pt: "audio", v: "ja" } } }));
  verif("série : un seul réglage (type tv, sans épisode)", JSON.stringify(w.reqs[0][2]) === '{"type":"tv","tmdb":1399,"audio":"ja","st":""}', w.reqs);

  // ---- pas de ligne : titre pas chez toi, Enfants, repli absent, fiche fermée
  w = monde({}); ouvrirFiche(w, FILM("fre", [], false)); await attendre();
  verif("film pas chez toi : pas de ligne, pas de requête", !w.corps.children.length && !w.reqs.length);
  w = monde({ enfants: true }); ouvrirFiche(w, FILM("fre/eng", ["fre"])); await attendre();
  verif("profil Enfants : pas de ligne, aucune requête", !w.corps.children.length && !w.reqs.length);
  w.ctx.pistesTitre.ouvrir();
  verif("profil Enfants : la feuille ne s'ouvre pas", w.ouvertes === 0);
  w = monde({ repli: false }); ouvrirFiche(w, FILM("fre/eng", ["fre"])); await attendre();
  verif("« Plus d'options » absent : rien n'est posé ailleurs", !w.corps.children.length && !w.reqs.length);
  w = monde({ ouverte: false }); ouvrirFiche(w, FILM("fre/eng", ["fre"])); await attendre();
  verif("fiche fermée : rien", !w.corps.children.length && !w.reqs.length);
  w = monde({}); ouvrirFiche(w, FILM("fre/eng", ["fre"])); await attendre();
  w.fiche = FILM("fre/eng", ["fre"], false); w.ctx.pistesTitre.poser();
  verif("le titre n'est plus chez toi : la ligne part", !w.corps.children.length);

  // ---- au lancement sur la TV
  w = monde({ reponse: () => ({ ok: true, applique: true, message: "Réglé pour ce titre : audio anglaise, sous-titres français." }) });
  await w.ctx.pistesTitreLance({ type: "movie", tmdb: 603 });
  verif("lancement : une demande d'application, sans rien d'autre", w.reqs.length === 1 && w.reqs[0][1] === "/w/pistes-titre/appliquer" && JSON.stringify(w.reqs[0][2]) === '{"type":"movie","tmdb":603}', w.reqs);
  verif("lancement : réglage appliqué, dit en une phrase", w.msgs.length === 1 && /Réglé pour ce titre/.test(w.msgs[0][0]), w.msgs);
  w = monde({ reponse: () => ({ ok: true, applique: false, message: "" }) });
  await w.ctx.pistesTitreLance({ type: "tv", tmdb: 1399 });
  verif("piste absente ou pas de réglage : aucun message, aucune erreur", w.msgs.length === 0 && w.reqs.length === 1);
  w = monde({ reponse: () => "panne" });
  let pl = false; try { await w.ctx.pistesTitreLance({ type: "movie", tmdb: 603 }); } catch (e) { pl = true; }
  verif("réseau coupé au lancement : silence, aucune exception", !pl && w.msgs.length === 0);
  w = monde({ enfants: true }); await w.ctx.pistesTitreLance({ type: "movie", tmdb: 603 });
  verif("Enfants : aucune demande au lancement", w.reqs.length === 0);
  w = monde({}); await w.ctx.pistesTitreLance({ type: "episode", tmdb: 1 }); await w.ctx.pistesTitreLance(null); await w.ctx.pistesTitreLance({ type: "movie" });
  verif("entrées invalides : aucune demande", w.reqs.length === 0);

  // ---- feuille ouverte avant que le réglage soit lu : un choix n'efface jamais l'autre ; lecture en panne = rien d'enregistré
  { let rends; const w2 = monde({ reponse: (u, o2) => (u.startsWith("/w/pistes-titre?") ? { ok: true, reglage: { audio: null, st: "fr" } } : { ok: true }) });
    const vrai = w2.ctx.fetch; let retenir = true;
    w2.ctx.fetch = async (u, o2) => { const r = await vrai(u, o2); if (retenir && u.startsWith("/w/pistes-titre?")) await new Promise(x => { rends = x; }); return r; };
    ouvrirFiche(w2, FILM("fre/eng", ["fre"])); await attendre();
    w2.ctx.pistesTitre.ouvrir(); const clic = w2.c.onclick({ target: { closest: q => (q === "[data-pt]" ? { dataset: { pt: "audio", v: "en" } } : null) } });
    await attendre(); verif("réglage pas encore lu : rien n'est enregistré", !w2.reqs.some(r => r[0] === "POST"), w2.reqs);
    retenir = false; while (rends) { const x = rends; rends = null; x(); await attendre(); }
    await clic; const po = w2.reqs.filter(r => r[0] === "POST");
    verif("réglage lu ensuite : la langue s'ajoute aux sous-titres retenus", po.length === 1 && po[0][2].audio === "en" && po[0][2].st === "fr", po);
    const w3 = monde({ reponse: u => (u.startsWith("/w/pistes-titre?") ? "panne" : { ok: true }) });
    ouvrirFiche(w3, FILM("fre/eng", ["fre"])); await attendre(); w3.ctx.pistesTitre.ouvrir();
    await w3.c.onclick({ target: { closest: q => (q === "[data-pt]" ? { dataset: { pt: "audio", v: "en" } } : null) } });
    verif("lecture en panne : rien d'enregistré, et c'est dit", !w3.reqs.some(r => r[0] === "POST") && w3.msgs.some(x => x[1] === "err"), [w3.reqs, w3.msgs]); }
  // ---- fiche ouverte avant le chargement de ce script (WebKit, 02/01/2027 : la ligne manquait sur un lien direct)
  w = monde({ avant: FILM("fre/eng", ["fre"]), reponse: () => ({ ok: true, reglage: null }) }); await attendre();
  verif("fiche ouverte avant le script : la ligne est posée, une fois", w.corps.children.filter(x => x.id === "pt-ligne").length === 1, w.corps.children.length);
  w = monde({ avant: FILM("fre/eng", ["fre"]), ouverte: false }); await attendre();
  verif("fiche déjà refermée avant le script : rien", !w.corps.children.length && !w.reqs.length);
  w = monde({ avant: FILM("fre/eng", ["fre"]), enfants: true }); await attendre();
  verif("fiche ouverte avant le script, Enfants : rien", !w.corps.children.length && !w.reqs.length);
  console.log("pistes-titre-js : %d vérifications, %d échec(s)", ok + ko, ko);
  process.exit(ko ? 1 : 0);
})();
