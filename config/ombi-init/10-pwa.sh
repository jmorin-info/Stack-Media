#!/usr/bin/with-contenv bash
# PWA (13/12/2026) : Ombi 4.53.10 fournit un fichier site.webmanifest mais ne le référence PAS dans index.html et n'a pas de service worker.
# Ce script (relancé à chaque démarrage du conteneur, idempotent) ajoute le lien vers le manifeste + les balises iOS/Android
# et remplace le manifeste par une version française (start_url, scope, display standalone). Aucune dépendance externe.
# v2 (18/12/2026, chantier portails) : couleurs alignées sur « Mes demandes » (#121826), compléments de traduction française
# (fr.json fusionné avec jq, l'original est gardé dans fr.json.orig), script du portail servi en fichier (/portail.js) au lieu
# du bouton en ligne : bouton flottant « Mes demandes » + bande-annonce de secours sur les fiches sans vidéo TMDb.
# v3 (18/12/2026, finitions) : compte « enfants » : Découvrir masqué (menu) et page d'accueil redirigée vers « Demandes »
# (/requests-list), bandeau permanent avec un lien vers la page 8480 en profil Enfants (?profil=enfants), boutons « Mes demandes »
# dirigés vers ce profil. Ombi n'a ni page d'accueil ni menu par compte : c'est fait ici, côté navigateur (rien n'est sécurisé par là).
# Le thème (CSS) n'est pas ici : réglage natif d'Ombi, posé par scripts/ombi-portail.py. Retour : plan/portails-20261218/ombi.md.
set -euo pipefail
W=/app/ombi/ClientApp/dist/browser
M=/app/ombi/wwwroot/images/favicon/site.webmanifest
T=/app/ombi/wwwroot/translations/fr.json
J=/app/ombi/wwwroot/portail.js
[ -f "$W/index.html" ] || exit 0
cat > "$M" <<'JSON'
{
  "name": "Médiathèque",
  "short_name": "Médiathèque",
  "description": "Demander un film ou une série",
  "lang": "fr",
  "start_url": "/",
  "scope": "/",
  "id": "/",
  "display": "standalone",
  "orientation": "any",
  "theme_color": "#121826",
  "background_color": "#121826",
  "icons": [
    { "src": "/images/favicon/android-chrome-192x192.png", "sizes": "192x192", "type": "image/png", "purpose": "any" },
    { "src": "/images/favicon/android-chrome-512x512.png", "sizes": "512x512", "type": "image/png", "purpose": "any" }
  ]
}
JSON
if ! grep -q 'rel="manifest"' "$W/index.html"; then
  sed -i 's#</head>#<link rel="manifest" href="/images/favicon/site.webmanifest"><meta name="theme-color" content="\#121826"><meta name="mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-title" content="Médiathèque"><meta name="apple-mobile-web-app-status-bar-style" content="black-translucent"></head>#' "$W/index.html"
fi
sed -i 's/name="theme-color" content="#1f1f1f"/name="theme-color" content="#121826"/' "$W/index.html"
sed -i 's/<html lang="en"/<html lang="fr"/' "$W/index.html"   # contrôle 18/12/2026 : page en français (évite la proposition « Traduire de l'anglais »)

# Traduction : clés absentes ou restées en anglais dans fr.json d'Ombi 4.53.10, et libellés de « Découvrir ».
# Fusion (jq, fourni par l'image) depuis l'original : relancer le script ne cumule rien ; retirer une clé ici la remet d'origine.
if [ -f "$T" ] && command -v jq >/dev/null; then
  [ -f "$T.orig" ] || cp -p "$T" "$T.orig"
  if jq -s '.[0] * .[1]' "$T.orig" - > "$T.tmp" <<'JSON'
{
  "NavigationBar": { "Donate": "Mes demandes" },
  "Discovery": { "UpcomingTab": "Bientôt", "PopularTab": "Populaire en ce moment", "RecentlyRequestedTab": "Demandes récentes",
                 "ViewDetails": "Voir la fiche" },
  "Login": { "Or": "ou", "BackToSignInOptions": "Retour aux options de connexion", "ShowPassword": "Afficher le mot de passe",
             "HidePassword": "Masquer le mot de passe", "Errors": { "UsernameRequired": "Le nom d'utilisateur est obligatoire" } },
  "Requests": { "SelectAll": "Tout sélectionner", "Select": "Sélectionner {{title}}", "GridSize": "Taille de la grille",
                "BulkActions": "Actions groupées ({{count}} éléments)", "ManageYourRequests": "Gérer mes demandes" },
  "MediaDetails": { "Quality4K": "Qualité (4K) :", "OverviewTitle": "Résumé", "TmdbRating": "Note TMDb", "Critics": "Critiques",
                    "Audience": "Public", "TrailerFor": "Bande-annonce de", "Minutes": "{{runtime}} minutes",
                    "EpisodeSelector": { "SelectAll": "Tout sélectionner", "EpisodeSelected": "épisode sélectionné",
                                         "EpisodesSelected": "épisodes sélectionnés" } }
}
JSON
  then chmod --reference="$T.orig" "$T.tmp"; mv -f "$T.tmp" "$T"
  else rm -f "$T.tmp"; echo "10-pwa.sh : fusion de fr.json impossible, traduction d'origine conservée" >&2; fi
fi

# Script du portail : bouton flottant « Mes demandes » (suivi des téléchargements, port 8480 du même hôte) et, sur une fiche
# sans bande-annonce TMDb, un lien « Bande-annonce (recherche YouTube) ». Aucun jeton ni secret côté navigateur.
cat > "$J" <<'JS'
/* Médiathèque : script du portail (config/ombi-init/10-pwa.sh, v4 du 19/12/2026) */
(function () {
  "use strict";
  var HOTE = location.hostname, SUIVI = "http://" + HOTE + ":8480/", SUIVI_ENFANTS = SUIVI + "?profil=enfants";
  var RELAIS_BA = SUIVI + "#fiche/";   /* 19/12 : fiche de la page 8480 avec la bande-annonce de media-trailers (jamais l'URL à jeton de 8485) */
  var vu = { cle: "", depuis: 0 };
  function bouton() {
    if (!document.body || document.getElementById("lien-demandes")) return;
    var a = document.createElement("a");
    a.id = "lien-demandes"; a.href = SUIVI; a.target = "_blank"; a.rel = "noopener";
    a.title = "Mes demandes : où en sont les téléchargements";
    a.innerHTML = '<i class="fas fa-tasks" aria-hidden="true"></i><span>Mes demandes</span>';
    document.body.appendChild(a);
  }
  function secours() {
    var m = location.pathname.match(/^\/details\/(movie|tv)\/(\d+)/), ex = document.getElementById("ba-secours");
    if (!m) { if (ex) ex.remove(); vu.cle = ""; return; }
    var cle = m[1] + ":" + m[2];
    if (vu.cle !== cle) { vu.cle = cle; vu.depuis = Date.now(); if (ex) ex.remove(); return; }
    var zone = document.querySelector(".hero-social"), h1 = document.querySelector("h1.hero-title");
    if (!zone || !h1) return;
    if (zone.querySelector("[data-testid=social-trailer]")) { if (ex) ex.remove(); return; }
    if (ex || Date.now() - vu.depuis < 2500) return;          /* laisse à Ombi le temps de charger les vidéos TMDb */
    var titre = h1.textContent.replace(/\s+/g, " ").trim(), a = document.createElement("a");
    a.id = "ba-secours"; a.target = "_blank"; a.rel = "noopener";
    if (RELAIS_BA) { a.href = RELAIS_BA + m[1] + "/" + m[2] + "/ba"; a.textContent = "▶ Bande-annonce (lecteur de la maison)"; }
    else { a.href = "https://www.youtube.com/results?search_query=" + encodeURIComponent(titre + " bande annonce vf");
           a.textContent = "▶ Bande-annonce (recherche YouTube)"; }
    zone.insertBefore(a, zone.firstChild);
  }
  function compte() {   /* nom du compte connecté (jeton de session d'Ombi, partie publique) : classe « mt-enfants » pour le thème */
    var n = "";
    try { var t = localStorage.getItem("id_token"); if (t) { var b = t.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
      n = (JSON.parse(decodeURIComponent(escape(atob(b)))).sub || "").toLowerCase(); } } catch (e) { n = ""; }
    if (document.body) document.body.classList.toggle("mt-enfants", n === "enfants");
    return n;
  }
  /* Compte « enfants » (v3) : pas de Découvrir (listes TMDb communes à tous les comptes), accueil = « Demandes », bandeau vers la page Enfants. */
  var STYLE_ENFANTS = "body.mt-enfants #nav-discover{display:none!important}" +
    "#bandeau-enfants{position:relative;z-index:5;display:flex;align-items:center;gap:12px;flex-wrap:wrap;justify-content:space-between;" +
    "margin:12px 16px 0;box-sizing:border-box;padding:10px 14px;border-radius:14px;background:#1c2538;border:2px solid #4d96ff;color:#eef1f7;" +
    "font:600 15px/1.3 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}" +
    "#bandeau-enfants a{display:inline-flex;align-items:center;min-height:40px;padding:8px 16px;border-radius:22px;background:#4d96ff;color:#fff!important;text-decoration:none;white-space:nowrap}";
  function enfants(n) {
    var ban = document.getElementById("bandeau-enfants"), st = document.getElementById("style-enfants");
    if (n !== "enfants") { if (ban) ban.remove(); if (st) st.remove(); return; }
    var p = location.pathname.replace(/\/+$/, "");
    if (p === "" || p === "/discover") { location.replace("/requests-list"); return; }   /* page d'accueil : « Demandes » au lieu de Découvrir */
    if (!st) { st = document.createElement("style"); st.id = "style-enfants"; st.textContent = STYLE_ENFANTS; document.head.appendChild(st); }
    if (!ban) {
      ban = document.createElement("div"); ban.id = "bandeau-enfants"; ban.setAttribute("role", "note");
      ban.innerHTML = '<span>Compte Enfants : pour chercher et demander des dessins animés, utilise la page Enfants.</span>' +
        '<a href="' + SUIVI_ENFANTS + '" target="_blank" rel="noopener">Ouvrir la page Enfants</a>';
    }
    var zone = document.querySelector(".mat-sidenav-content, mat-sidenav-content") || document.body;   /* en tête du contenu, sous la barre d'Ombi */
    var barre = zone.querySelector(":scope > .top-bar"), apres = barre ? barre.nextSibling : zone.firstChild;
    if (ban.parentNode !== zone || (barre && ban.previousSibling !== barre)) zone.insertBefore(ban, apres);
    var b = document.getElementById("lien-demandes"); if (b && b.href !== SUIVI_ENFANTS) b.href = SUIVI_ENFANTS;
    var d = document.getElementById("nav-userDonate"), a = d && (d.tagName === "A" ? d : d.querySelector("a"));
    if (a && a.getAttribute("href") !== SUIVI_ENFANTS) a.setAttribute("href", SUIVI_ENFANTS);
  }
  /* 19/12 : sur une fiche, au téléphone, le bouton flottant masquait « Afficher la collection » : il s'efface (l'entrée de menu reste). */
  function fiche() {
    if (!document.getElementById("style-portail")) { var s = document.createElement("style"); s.id = "style-portail";
      s.textContent = "@media (max-width:700px){body.mt-fiche #lien-demandes{display:none}}"; document.head.appendChild(s); }
    document.body.classList.toggle("mt-fiche", /^\/details\//.test(location.pathname));
  }
  function tour() { try { var n = compte(); bouton(); enfants(n); secours(); fiche(); } catch (e) { /* jamais bloquant pour Ombi */ } }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", tour); else tour();
  setInterval(tour, 1000);
})();
JS
chmod 644 "$J"

# index.html : l'ancien bouton en ligne (v1, 13/12) est retiré, le script du portail est référencé une seule fois.
sed -i 's#<script id="lien-demandes-js">[^<]*</script>##' "$W/index.html"
sed -i 's#src="/portail.js?v=[0-9]*"#src="/portail.js?v=5"#' "$W/index.html"   # version : force le rechargement du script
if ! grep -q 'src="/portail.js' "$W/index.html"; then
  sed -i 's#</body>#<script id="portail-js" src="/portail.js?v=5" defer></script></body>#' "$W/index.html"
fi
