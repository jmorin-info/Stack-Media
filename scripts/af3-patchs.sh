#!/usr/bin/env bash
# af3-patchs.sh : patchs à marqueurs d'Arctic Fuse 3 et gel des mises à jour automatiques (box AM6B+, tâche V1-01, SPEC-PRODUIT § 2.5).
#
# Modes :
#   --verifier            LECTURE SEULE. Contrôle : cible CoreELEC ; versions d'AF3, TMDb Helper et SkinVariables (fichier
#                         plan/am6b/kit/af3-patchs/versions-attendues.txt) ; règles « mise à jour automatique désactivée »
#                         (Addons33.db, table update_rules, updateRule=1) ; patchs DISPO (v2) et DEMANDES présents ; patchs maison du
#                         skin (provenance A/H, bande-annonce plein écran, séance au départ, logos de studios, et depuis le lot UI/UX
#                         skin-patchs du 19/12 : focus au retour de lecture, vignette « À suivre », bouton Bande-annonce sans source,
#                         pastille FEL) ; correctifs tiers (LPM FINITIONS-20261219, autocomplétion client=firefox) ; traduction
#                         française complète (skin-francais/francais.py verifier) ; XML bien formé ; 0 « Misplaced [ » depuis le
#                         dernier chargement du skin. Code 0 = conforme ; 1 = écart (à corriger par --appliquer, en particulier après
#                         une mise à jour manuelle).
#   --simuler             ce que ferait --appliquer, sans rien écrire.
#   --appliquer           (hors lecture, sous KODI-VERROU pris par l'outil) pose les règles absentes, rejoue TOUT ce que --verifier
#                         contrôle et qui manque (I-10) : DEMANDES puis DISPO, traduction, les 8 patchs maison du skin (joués sur des
#                         copies à la station puis renvoyés), LPM (si LPM 1.1.0) et autocomplétion ; recharge le skin si un fichier du
#                         skin a changé ET que l'écran est au repos (sinon le dit : à recharger plus tard). Idempotent.
#   --retour [regles|skin|maison|uiux|tout]   (défaut : regles) regles : retire les règles posées (= mise à jour automatique
#                         réactivée) ; skin : retire DISPO + DEMANDES et remet strings.po.avant-francais ; maison : retire les 8 patchs
#                         maison du skin (mode « retour » de chaque script du kit, octet pour octet) ; uiux : retire seulement les 4
#                         patchs du lot UI/UX du 19/12 ; tout = regles + skin + maison. LPM et autocomplétion : pas de retour ici
#                         (copies *.avant-af3 sur la box, CONFIG-APPLIQUEE § 42).
#   TMDb Helper (20/12) : correctif TMDBH-FR (kit/tmdbh-fr : langues, récompenses OMDb, montants en français), rejoué par --appliquer, contrôlé par
#                         --verifier, retiré par --retour tmdbh (copies *.avant-af3 sur la box) ; le service TMDb Helper est relancé (Addons.SetAddonEnabled).
# Les règles de mise à jour sont lues par Kodi à son démarrage : une écriture prend effet au prochain démarrage de Kodi
# (l'outil ne redémarre jamais Kodi). Réglage global general.addonupdates : seulement affiché (1 = prévenir sans installer).
# Garde-fous : hostname et os-release CoreELEC vérifiés, aucune écriture pendant une lecture, KODI-VERROU (ligne « af3-patchs … »),
#   copie datée sur la box (/storage/backup-claude-<TS>-af3-patchs/) et sur la station (sauvegardes/af3-patchs/<TS>/),
#   aucune commande CEC, aucun redémarrage, aucun changement de profil. Secrets : SSH_ASKPASS (fichier 600 en /dev/shm), jamais affichés.
set -euo pipefail
umask 077

PILE=/srv/media-stack
KIT=$PILE/plan/am6b/kit
VERROU=$PILE/KODI-VERROU
VERSIONS=$KIT/af3-patchs/versions-attendues.txt
ADDONS=(skin.arctic.fuse.3 plugin.video.themoviedb.helper script.skinvariables service.languagepreferencemanager script.module.autocompletion service.upnext screensaver.arctic.mirage)   # + 3 add-ons tiers patchés ou réglés (finitions 19/12)
SKIN=${AF3_SKIN:-/storage/.kodi/addons/skin.arctic.fuse.3}   # AF3_SKIN : copie d essai (preuve de --appliquer après une mise à jour du skin)
DB=/storage/.kodi/userdata/Database/Addons33.db
TS=$(date +%Y%m%d-%H%M%S)
# fichiers du skin touchés par les patchs maison (copiés par sauvegarder() avant toute écriture)
FICHIERS_MAISON=(Custom_1123_Dialog_Trailer.xml Includes_Actions.xml Includes_Images.xml MyVideoNav.xml Custom_1143_OSD_NextOverlay.xml Includes_DialogInfo.xml Includes_InfoLine.xml Includes_Paths.xml DialogSeekBar.xml Custom_1148_OSD_VideoStreams.xml Includes_Maps_MPAA.xml Includes_Font.xml Includes_Animations.xml Dialog_Parts.xml Includes_Labels.xml Includes_OSD.xml VideoOSD.xml Includes_Layouts.xml Includes_Buttons.xml DialogVideoInfo.xml)   # + design TV (22/12)

usage() { echo "usage : $0 --verifier | --simuler | --appliquer | --retour [regles|skin|maison|uiux|tmdbh|tout]" >&2; exit 2; }
MODE=${1:-}; QUOI=${2:-regles}
case $MODE in --verifier|--simuler|--appliquer) [[ $# -eq 1 ]] || usage ;; --retour) [[ $QUOI =~ ^(regles|skin|maison|uiux|tmdbh|tout)$ && $# -le 2 ]] || usage ;; *) usage ;; esac

sec() { grep -m1 "^$1=" "$PILE/secrets/$2" | cut -d= -f2- | tr -d '\r\n'; }
TMP=$(mktemp -d /dev/shm/af3-patchs.XXXXXX 2>/dev/null || mktemp -d); chmod 700 "$TMP"
VERROU_PRIS=0
fin() { local rc=$?; [[ $VERROU_PRIS == 1 ]] && grep -q '^af3-patchs' "$VERROU" 2>/dev/null && rm -f "$VERROU"; rm -rf "$TMP"; exit $rc; }
trap fin EXIT
sec COREELEC_PASSWORD media.env > "$TMP/pw"; printf '#!/bin/sh\ncat %s\n' "$TMP/pw" > "$TMP/ap"; chmod 700 "$TMP/ap"; chmod 600 "$TMP/pw"
printf 'user = "%s:%s"\n' "$(sec KODI_WEB_USER apps.env)" "$(sec KODI_WEB_PASSWORD apps.env)" > "$TMP/curl"; chmod 600 "$TMP/curl"
H=$(sec COREELEC_HOST media.env)
rssh() { SSH_ASKPASS=$TMP/ap SSH_ASKPASS_REQUIRE=force ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=accept-new \
  -o UserKnownHostsFile=$PILE/config/kodi-ssh/known_hosts -o PubkeyAuthentication=no -o PreferredAuthentications=password,keyboard-interactive \
  -o NumberOfPasswordPrompts=1 -o LogLevel=ERROR -o ControlMaster=auto -o "ControlPath=$TMP/cm" -o ControlPersist=120 root@"$H" "$@"; }
rpc() { curl -s -m 10 -K "$TMP/curl" -H 'Content-Type: application/json' -d "$1" "http://$H:8080/jsonrpc" || true; }
die() { echo "ERREUR : $*" >&2; exit 1; }

[[ $(rssh hostname </dev/null) == CoreELEC ]] && rssh 'grep -qi coreelec /etc/os-release' </dev/null || die "hôte $H non CoreELEC : arrêt"
echo "cible : CoreELEC confirmé ($H)"

ECARTS=0
ecart() { echo "  ÉCART : $*"; ECARTS=$((ECARTS+1)); }
ok() { echo "  ok : $*"; }

verifier() {
  local a v att r
  echo "== versions"
  for a in "${ADDONS[@]}"; do
    v=$(rssh "python3 -I -c 'import sys,xml.etree.ElementTree as E;print(E.parse(sys.argv[1]).getroot().get(\"version\"))' $SKIN/../$a/addon.xml" </dev/null || true)
    att=$(awk -v a="$a" '$1==a{print $2}' "$VERSIONS" 2>/dev/null || true)
    if [[ -z $att ]]; then ecart "$a $v : aucune version attendue dans $VERSIONS"
    elif [[ $v == "$att" ]]; then ok "$a $v"
    else ecart "$a installé $v, attendu $att : mise à jour détectée, rejouer --appliquer puis mettre à jour $VERSIONS"; fi
  done
  echo "== mises à jour automatiques (update_rules, lues par Kodi au démarrage)"
  for a in "${ADDONS[@]}"; do
    r=$(rssh "sqlite3 -readonly $DB \"select count(*) from update_rules where addonID='$a' and updateRule=1\"" </dev/null)
    [[ $r -ge 1 ]] && ok "$a : mise à jour automatique désactivée" || ecart "$a : mise à jour automatique active"
  done
  echo "  réglage global general.addonupdates = $(rssh "sed -n 's:.*<setting id=\"general.addonupdates\"[^>]*>\([0-9]*\)<.*:\1:p' /storage/.kodi/userdata/profiles/home/guisettings.xml | head -1" </dev/null) (profil home, M-14 ; 0 installer, 1 prévenir, 2 jamais)"
  echo "== patchs du skin"
  r=$(rssh 'python3 -I - etat' < "$KIT/skin-dispo/patch-skin.py"); [[ $r == *"affiches : présent v2"*"fiche : présent v2"* ]] && ok "DISPO $r" || ecart "DISPO $r"
  r=$(rssh 'python3 -I - etat' < "$KIT/skin-demandes/patch-skin.py"); [[ $r == *"patch : présent"* ]] && ok "DEMANDES $r" || ecart "DEMANDES $r"
  r=$(rssh "grep -l 'FINITIONS:' $SKIN/1080i/*.xml 2>/dev/null | wc -l" </dev/null); echo "  info : $r fichier(s) avec un marqueur FINITIONS:"
  r=$(rssh "grep -c 'FINITIONS:BA-PLEIN-ECRAN' $SKIN/1080i/Custom_1123_Dialog_Trailer.xml 2>/dev/null" </dev/null || true)
  [[ ${r:-0} -ge 1 ]] && ok "bande-annonce en plein écran (kit ba-plein-ecran)" || ecart "bande-annonce plein écran absente (rejouer kit/ba-plein-ecran/patch-ba.py)"
  r=$(rssh "grep -c 'PROVENANCE' $SKIN/1080i/Includes_Layouts.xml $SKIN/1080i/DialogVideoInfo.xml 2>/dev/null | awk -F: '{s+=\$2} END{print s+0}'" </dev/null || true)
  [[ ${r:-0} -ge 6 ]] && ok "pastilles de provenance A/H (kit skin-provenance)" || ecart "pastilles de provenance absentes (rejouer kit/skin-provenance/patch-provenance.py)"
  r=$(rssh "grep -c 'SEANCE-DEPART' $SKIN/1080i/Includes_Actions.xml 2>/dev/null || true" </dev/null)
  [[ ${r:-0} -ge 2 ]] && ok "séance au départ du film (kit seance-depart)" || ecart "séance au départ du film absente (af3-patchs.sh --appliquer)"
  r=$(rssh "grep -c 'V3-10 LOGOS' $SKIN/1080i/Includes_Images.xml 2>/dev/null || true" </dev/null)
  [[ ${r:-0} -ge 2 ]] && ok "logos de studios (kit v3-logos)" || ecart "logos de studios absents (af3-patchs.sh --appliquer)"
  # lot UI/UX skin-patchs (19/12) : état lu par le mode « verifier » du script du kit, sur une copie du fichier de la box
  verif_local "focus au retour de lecture, fenêtre 10025 (UIUX-11)" "$KIT/focus-retour/patch-focus.py" "$SKIN/1080i/MyVideoNav.xml"
  verif_local "vignette « À suivre » de l'OSD, fenêtre 1143 (UIUX-11)" "$KIT/focus-retour/patch-suivre.py" "$SKIN/1080i/Custom_1143_OSD_NextOverlay.xml"
  verif_local "bouton Bande-annonce masqué sans source jouable (V2-09)" "$KIT/ba-plein-ecran/patch-bouton-ba.py" "$SKIN/1080i/Includes_DialogInfo.xml"
  verif_local "pastille FEL dans la ligne qualité (V2-06)" "$KIT/af3-patchs/patch-fel.py" "$SKIN/1080i/Includes_InfoLine.xml"
  verif_local "liste d'épisodes de l'OSD sans saison (TMDb Helper, 19/12)" "$KIT/af3-patchs/patch-osd-episodes.py" "$SKIN/1080i/Includes_Paths.xml"
  verif_local "indice OSD « appuyer bas » en zone sûre (20/12)" "$KIT/af3-patchs/patch-hint-osd.py" "$SKIN/1080i/DialogSeekBar.xml"
  verif_local "ligne « Infos techniques » du panneau Vidéo (20/12)" "$KIT/af3-patchs/patch-infos-techniques.py" "$SKIN/1080i/Custom_1148_OSD_VideoStreams.xml"
  verif_local "date de sortie étiquetée « Sortie » (design 20/12)" "$KIT/af3-patchs/patch-sortie.py" "$SKIN/1080i/Includes_InfoLine.xml"
  verif_local "ligne technique de la fiche lisible : HEVC • 4K • 16:9 • DTS-HD MA (design 22/12)" "$KIT/af3-patchs/patch-ligne-tech.py" "$SKIN/1080i/Includes_DialogInfo.xml"
  verif_local "repli de police CJK : japonais et coréen lisibles (design 22/12, DESIGN-CJK)" "$KIT/af3-patchs/patch-cjk.py" "$SKIN/1080i/Includes_Font.xml"
  cjk_polices verifier
  verif_local "classification en français (design 20/12)" "$KIT/af3-patchs/patch-classification.py" "$SKIN/1080i/Includes_Maps_MPAA.xml"
  verif_local "bouton ⏭ de l'OSD = épisode suivant (OSD-SUIVANT, box-episodes-20261222)" "$KIT/af3-patchs/patch-osd-suivant.py" "$SKIN/1080i/Includes_Actions.xml"
  verif_local "pastille de disponibilité A/H et bandeau vert de la fiche masqué (design 20/12, lot 4)" "$KIT/af3-patchs/patch-pastille.py" "$SKIN/1080i/Includes_Layouts.xml" "$SKIN/1080i/DialogVideoInfo.xml"
  design_tv verif_local
  echo "== correctifs d'add-ons tiers (finitions 19/12, à rejouer après une mise à jour : CONFIG-APPLIQUEE § 42)"
  r=$(rssh "grep -c 'FINITIONS-20261219' /storage/.kodi/addons/service.languagepreferencemanager/resources/lib/prefutils.py 2>/dev/null" </dev/null || true)
  [[ ${r:-0} -ge 2 ]] && ok "LPM : sous-titres régionaux (Canadian/Québec) après la variante de référence" || ecart "LPM : correctif sous-titres régionaux absent (rejouer plan/am6b/kit/lpm-regional/)"
  r=$(rssh "grep -c 'client=firefox' /storage/.kodi/addons/script.module.autocompletion/lib/AutoCompletion.py 2>/dev/null" </dev/null || true)
  [[ ${r:-0} -ge 1 ]] && ok "autocomplétion : fournisseur Google en JSON (client=firefox)" || ecart "autocomplétion : correctif client=firefox absent (suggestions vides)"
  r=$(tmdbh_etat v); [[ $r != *absent* && $r == *present* ]] && ok "TMDb Helper : langues, récompenses et montants en français (kit tmdbh-fr)" || ecart "TMDb Helper : francisation absente ou partielle ($r) (af3-patchs.sh --appliquer)"
  echo "== traduction française"
  rssh "cat $SKIN/language/resource.language.fr_fr/strings.po" </dev/null > "$TMP/fr.po"
  rssh "cat $SKIN/language/resource.language.en_gb/strings.po" </dev/null > "$TMP/en.po"
  if r=$(python3 -I "$KIT/skin-francais/francais.py" verifier "$TMP/fr.po" "$TMP/en.po" 2>&1); then ok "français : $(head -1 <<<"$r")"; else ecart "français : $(head -1 <<<"$r")"; fi
  echo "== XML et journal"
  r=$(rssh "python3 -I -c 'import sys,xml.etree.ElementTree as E
for f in sys.argv[1:]: E.parse(f)
print(\"bien formés\")' $SKIN/1080i/Includes_Layouts.xml $SKIN/1080i/DialogVideoInfo.xml $SKIN/1080i/Includes_DialogInfo.xml $SKIN/1080i/MyVideoNav.xml $SKIN/1080i/Custom_1143_OSD_NextOverlay.xml $SKIN/1080i/Includes_InfoLine.xml 2>&1 | tail -1" </dev/null)
  [[ $r == "bien formés" ]] && ok "XML $r" || ecart "XML : $r"
  r=$(rssh "awk '/Loading skin file/{n=0} /Misplaced \\[/{n++} END{print n+0}' /storage/.kodi/temp/kodi.log" </dev/null)
  [[ $r == 0 ]] && ok "0 « Misplaced [ » depuis le dernier chargement du skin" || ecart "$r « Misplaced [ » depuis le dernier chargement du skin"
}

au_repos() { local r; r=$(rpc '{"jsonrpc":"2.0","method":"Player.GetActivePlayers","id":1}'); [[ $r == *'"result":[]'* ]]; }
prendre_verrou() {
  au_repos || die "lecture en cours (ou Kodi muet) : rien n'est écrit, réessayer plus tard"
  ( set -o noclobber; echo "af3-patchs $MODE $TS pid $$" > "$VERROU" ) 2>/dev/null || die "KODI-VERROU déjà pris : $(head -c 120 "$VERROU")"
  VERROU_PRIS=1
}
sauvegarder() {
  local B=/storage/backup-claude-$TS-af3-patchs L=$PILE/sauvegardes/af3-patchs/$TS
  rssh "set -e; mkdir -p $B; sqlite3 $DB \".backup $B/Addons33.db\"; cp -p $SKIN/1080i/Includes_Layouts.xml $SKIN/1080i/DialogVideoInfo.xml $SKIN/language/resource.language.fr_fr/strings.po $B/; for f in ${FICHIERS_MAISON[*]}; do cp -p $SKIN/1080i/\$f $B/; done; sqlite3 -readonly $DB 'select * from update_rules' > $B/update_rules.avant.txt; mkdir -p $B/tmdbh; for f in monitor/common.py items/listitem.py monitor/listitemfinaliser.py; do cp -p $TMDBH/resources/tmdbhelper/lib/\$f $B/tmdbh/\$(echo \$f | tr / _); done" </dev/null
  mkdir -p "$L"; SSH_ASKPASS=$TMP/ap SSH_ASKPASS_REQUIRE=force scp -rq -o UserKnownHostsFile=$PILE/config/kodi-ssh/known_hosts -o ControlPath="$TMP/cm" "root@$H:$B/*" "$L/"
  echo "copie : box $B ; station $L"
}
recharger() { au_repos || { echo "  lecture démarrée entre-temps : rechargement du skin NON fait (à faire hors lecture)"; return 0; }
  [[ $(rpc '{"jsonrpc":"2.0","method":"XBMC.GetInfoBooleans","params":{"booleans":["System.ScreenSaverActive","System.IdleTime(600)"]},"id":1}') == *'":true'* ]] || { echo "  écran pas au repos : rechargement du skin NON fait (à refaire quand personne ne regarde, n° 18)"; return 0; }
  rssh 'kodi-send --action="ReloadSkin()" >/dev/null 2>&1' </dev/null; echo "  ReloadSkin() demandé"; }

appliquer() {   # $1 = 1 pour écrire
  local a r ecr=$1 skin_change=0
  echo "== règles de mise à jour"
  for a in "${ADDONS[@]}"; do
    r=$(rssh "sqlite3 -readonly $DB \"select count(*) from update_rules where addonID='$a' and updateRule=1\"" </dev/null)
    if [[ $r -ge 1 ]]; then echo "  $a : déjà désactivée"
    elif [[ $ecr == 1 ]]; then rssh "sqlite3 $DB \"insert into update_rules(addonID,updateRule) values('$a',1)\"" </dev/null; echo "  $a : mise à jour automatique désactivée (effet au prochain démarrage de Kodi)"
    else echo "  $a : serait désactivée"; fi
  done
  echo "== patchs du skin"
  r=$(rssh 'python3 -I - etat' < "$KIT/skin-demandes/patch-skin.py")
  if [[ $r == *"patch : présent"* ]]; then echo "  DEMANDES : déjà posé"
  elif [[ $ecr == 1 ]]; then rssh 'python3 -I - appliquer' < "$KIT/skin-demandes/patch-skin.py"; skin_change=1
  else echo "  DEMANDES : serait posé"; fi
  r=$(rssh 'python3 -I - etat' < "$KIT/skin-dispo/patch-skin.py")
  if [[ $r == *"affiches : présent v2"*"fiche : présent v2"* ]]; then echo "  DISPO : déjà posé (v2)"
  elif [[ $ecr == 1 ]]; then rssh 'python3 -I - appliquer' < "$KIT/skin-dispo/patch-skin.py"; skin_change=1
  else echo "  DISPO : serait posé ($r)"; fi
  echo "== traduction française"
  rssh "cat $SKIN/language/resource.language.fr_fr/strings.po" </dev/null > "$TMP/fr.po"
  rssh "cat $SKIN/language/resource.language.en_gb/strings.po" </dev/null > "$TMP/en.po"
  if python3 -I "$KIT/skin-francais/francais.py" verifier "$TMP/fr.po" "$TMP/en.po" >/dev/null 2>&1; then echo "  français : complet"
  elif [[ $ecr == 1 ]]; then
    python3 -I "$KIT/skin-francais/francais.py" appliquer "$TMP/fr.po" "$TMP/en.po" | sed 's/^/  /'
    local F=$SKIN/language/resource.language.fr_fr/strings.po
    rssh "[ -e $F.avant-francais ] || cp -p $F $F.avant-francais; cat > $F.claude-new && mv -f $F.claude-new $F" < "$TMP/fr.po"; skin_change=1
  else echo "  français : serait complété"; fi
  echo "== patchs maison sur copie locale (I-10, revue 19/12)"
  patch_local "provenance A/H" "$KIT/skin-provenance/patch-provenance.py" "$SKIN/1080i/Includes_Layouts.xml" "$SKIN/1080i/DialogVideoInfo.xml"
  patch_local "bande-annonce plein écran" "$KIT/ba-plein-ecran/patch-ba.py" "$SKIN/1080i/Custom_1123_Dialog_Trailer.xml"
  patch_local "séance au départ du film" "$KIT/seance-depart/patch-lecture.py" "$SKIN/1080i/Includes_Actions.xml"
  patch_local "logos de studios" "$KIT/v3-logos/patch-logos.py" "$SKIN/1080i/Includes_Images.xml"
  cjk_polices poser
  uiux_patchs patch_local
  patch_local "pastille de disponibilité A/H (design 20/12, après la provenance)" "$KIT/af3-patchs/patch-pastille.py" "$SKIN/1080i/Includes_Layouts.xml" "$SKIN/1080i/DialogVideoInfo.xml"
  design_tv patch_local
  echo "== correctifs d'add-ons tiers"
  local L=/storage/.kodi/addons/service.languagepreferencemanager v
  r=$(rssh "grep -c FINITIONS-20261219 $L/resources/lib/prefutils.py 2>/dev/null || true" </dev/null)
  v=$(rssh "python3 -I -c 'import sys,xml.etree.ElementTree as E;print(E.parse(sys.argv[1]).getroot().get(\"version\"))' $L/addon.xml" </dev/null || true)
  if [[ ${r:-0} -ge 2 ]]; then echo "  LPM : déjà posé"
  elif [[ $v != 1.1.0 ]]; then echo "  LPM $v : correctif NON reposé (écrit pour 1.1.0) : à refaire à la main (kit lpm-regional)"
  elif [[ $ecr == 1 ]]; then rssh "cp -p $L/resources/lib/prefutils.py $L/resources/lib/prefutils.py.avant-af3; cat > $L/resources/lib/prefutils.py.n && mv $L/resources/lib/prefutils.py.n $L/resources/lib/prefutils.py && rm -rf $L/resources/lib/__pycache__" < "$KIT/lpm-regional/prefutils.py"
    rpc '{"jsonrpc":"2.0","method":"Addons.SetAddonEnabled","params":{"addonid":"service.languagepreferencemanager","enabled":false},"id":1}' >/dev/null; sleep 2
    rpc '{"jsonrpc":"2.0","method":"Addons.SetAddonEnabled","params":{"addonid":"service.languagepreferencemanager","enabled":true},"id":1}' >/dev/null; echo "  LPM : correctif reposé, service relancé"
  else echo "  LPM : serait reposé"; fi
  local AC=/storage/.kodi/addons/script.module.autocompletion/lib/AutoCompletion.py
  r=$(rssh "grep -c 'client=firefox' $AC 2>/dev/null || true" </dev/null)
  if [[ ${r:-0} -ge 1 ]]; then echo "  autocomplétion : déjà posé"
  elif [[ $ecr == 1 ]]; then rssh "cp -p $AC $AC.avant-af3; sed -i 's|json=t&client=serp\"|json=t\\&client=firefox\"  # FINITIONS-20261219 : serp renvoie du JSONP|' $AC && rm -rf \$(dirname $AC)/__pycache__ && grep -c client=firefox $AC" </dev/null | sed 's/^/  autocomplétion : posé (/;s/$/)/'
  else echo "  autocomplétion : serait posé"; fi
  r=$(tmdbh_etat a)
  if [[ $r != *absent* && $r == *present* ]]; then echo "  TMDb Helper (TMDBH-FR) : déjà posé"
  elif [[ $ecr == 1 ]]; then
    if tmdbh_poser appliquer; then echo "  TMDb Helper (TMDBH-FR) : déjà conforme"; else echo "  TMDb Helper (TMDBH-FR) : posé"; tmdbh_relancer; fi
  else echo "  TMDb Helper (TMDBH-FR) : serait posé ($r)"; fi
  [[ $ecr == 1 && $skin_change == 1 ]] && recharger
  return 0
}

# patch_local NOM SCRIPT FICHIER [FICHIER2] : patch maison joué sur la STATION sur des copies des fichiers de la box (les scripts du kit
# prennent les chemins en argument), renvoyé seulement s'il manquait ; copie d'origine gardée une fois (*.avant-af3).
patch_local() {
  local nom=$1 sc=$2; shift 2; local f locaux=() i=0 etat
  for f in "$@"; do rssh "cat $f" </dev/null > "$TMP/pl$i.xml"; locaux+=("$TMP/pl$i.xml"); i=$((i+1)); done
  etat=$(python3 -I "$sc" verifier "${locaux[@]}" 2>&1)
  if [[ $etat == *present* && $etat != *absent* ]]; then echo "  $nom : déjà posé"; return 0; fi
  if [[ $ecr != 1 ]]; then echo "  $nom : serait posé ($etat)"; return 0; fi
  python3 -I "$sc" appliquer "${locaux[@]}" >/dev/null || { ecart "$nom : échec du patch sur copie, rien envoyé"; return 0; }
  i=0; for f in "$@"; do rssh "[ -e $f.avant-af3 ] || cp -p $f $f.avant-af3; cat > $f.claude-new && mv -f $f.claude-new $f" < "$TMP/pl$i.xml"; i=$((i+1)); done
  echo "  $nom : posé"; skin_change=1
}

# cjk_polices verifier|poser : les 3 polices Inter + CJK du kit (kit/af3-patchs/polices-cjk, fabriquées par construire.py) dans fonts/ du skin ;
# déposées AVANT le patch XML qui les référence (sinon le skin chercherait un fichier absent). Comparaison par md5. Retour : le patch XML est retiré
# par --retour maison|uiux|tout ; les fichiers *-CJK.ttf restent sur le disque (inoffensifs, 9 Mo).
cjk_polices() {
  local f src lm bm
  for f in Inter-Regular-CJK.ttf Inter-Light-CJK.ttf Inter-Bold-CJK.ttf; do
    src=$KIT/af3-patchs/polices-cjk/$f; lm=$(md5sum < "$src" | cut -d' ' -f1)
    bm=$(rssh "md5sum < $SKIN/fonts/$f 2>/dev/null || true" </dev/null | cut -d' ' -f1)
    if [[ $bm == "$lm" ]]; then [[ $1 == verifier ]] && ok "police $f en place"; continue; fi
    if [[ $1 == verifier ]]; then ecart "police $f absente ou différente (af3-patchs.sh --appliquer)"
    elif [[ $ecr == 1 ]]; then rssh "cat > $SKIN/fonts/$f.claude-new && mv -f $SKIN/fonts/$f.claude-new $SKIN/fonts/$f" < "$src"; echo "  police $f déposée"
    else echo "  police $f serait déposée"; fi
  done
  return 0
}

# les 5 patchs du lot UI/UX skin-patchs (19/12, dont le correctif OSD sans saison), joués par patch_local (appliquer) ou retour_local (retour)
uiux_patchs() {
  "$1" "focus au retour de lecture (10025)" "$KIT/focus-retour/patch-focus.py" "$SKIN/1080i/MyVideoNav.xml"
  "$1" "vignette « À suivre » (1143)" "$KIT/focus-retour/patch-suivre.py" "$SKIN/1080i/Custom_1143_OSD_NextOverlay.xml"
  "$1" "bouton Bande-annonce sans source (V2-09)" "$KIT/ba-plein-ecran/patch-bouton-ba.py" "$SKIN/1080i/Includes_DialogInfo.xml"
  "$1" "pastille FEL (V2-06)" "$KIT/af3-patchs/patch-fel.py" "$SKIN/1080i/Includes_InfoLine.xml"
  "$1" "liste d'épisodes de l'OSD sans saison (TMDb Helper)" "$KIT/af3-patchs/patch-osd-episodes.py" "$SKIN/1080i/Includes_Paths.xml"
  "$1" "indice « appuyer bas : liste de lecture » remonté en zone sûre (20/12)" "$KIT/af3-patchs/patch-hint-osd.py" "$SKIN/1080i/DialogSeekBar.xml"
  "$1" "ligne « Infos techniques » du panneau Vidéo de l'OSD (20/12)" "$KIT/af3-patchs/patch-infos-techniques.py" "$SKIN/1080i/Custom_1148_OSD_VideoStreams.xml"
  "$1" "date de sortie « Sortie » (design 20/12)" "$KIT/af3-patchs/patch-sortie.py" "$SKIN/1080i/Includes_InfoLine.xml"
  "$1" "ligne technique de la fiche lisible (design 22/12)" "$KIT/af3-patchs/patch-ligne-tech.py" "$SKIN/1080i/Includes_DialogInfo.xml"
  "$1" "repli de police CJK (design 22/12)" "$KIT/af3-patchs/patch-cjk.py" "$SKIN/1080i/Includes_Font.xml"
  "$1" "classification en français (design 20/12)" "$KIT/af3-patchs/patch-classification.py" "$SKIN/1080i/Includes_Maps_MPAA.xml"
  "$1" "bouton ⏭ de l'OSD = épisode suivant (OSD-SUIVANT, 22/12)" "$KIT/af3-patchs/patch-osd-suivant.py" "$SKIN/1080i/Includes_Actions.xml"
}

# TMDBH-FR (20/12/2026) : francisation de TMDb Helper (langues, récompenses, montants), kit/tmdbh-fr. Arbre local reconstitué depuis les 3 fichiers de la box.
TMDBH=/storage/.kodi/addons/plugin.video.themoviedb.helper
TMDBH_FICHIERS=(monitor/common.py items/listitem.py monitor/listitemfinaliser.py addon/fr_format.py)
tmdbh_arbre() {   # $1 = dossier local ; recopie les fichiers de la box (cat), le module peut manquer
  local f; for f in "${TMDBH_FICHIERS[@]}"; do mkdir -p "$1/resources/tmdbhelper/lib/$(dirname "$f")"; rssh "cat $TMDBH/resources/tmdbhelper/lib/$f 2>/dev/null" </dev/null > "$1/resources/tmdbhelper/lib/$f" || true; done
  [[ -s $1/resources/tmdbhelper/lib/addon/fr_format.py ]] || rm -f "$1/resources/tmdbhelper/lib/addon/fr_format.py"
}
tmdbh_etat() { local d=$TMP/tmdbh-$1; rm -rf "$d"; mkdir -p "$d"; tmdbh_arbre "$d"; python3 -I "$KIT/tmdbh-fr/patch-tmdbh.py" verifier "$d" 2>&1 || true; }
tmdbh_poser() {   # $1 = appliquer|retour ; renvoie les fichiers modifiés (copie *.avant-af3 gardée une fois) ; 0 = rien à faire, 1 = modifié
  local d=$TMP/tmdbh-w f L=resources/tmdbhelper/lib n=0; rm -rf "$d"; mkdir -p "$d"; tmdbh_arbre "$d"; cp -r "$d" "$d.avant"
  python3 -I "$KIT/tmdbh-fr/patch-tmdbh.py" "$1" "$d" >/dev/null || { ecart "TMDb Helper : échec du correctif sur copie, rien envoyé"; return 0; }
  for f in "${TMDBH_FICHIERS[@]}"; do
    if [[ $1 == retour && ! -e $d/$L/$f ]]; then
      rssh "rm -f $TMDBH/$L/$f $TMDBH/$L/${f%/*}/__pycache__/$(basename "${f%.py}").*" </dev/null; n=1; continue; fi
    cmp -s "$d/$L/$f" "$d.avant/$L/$f" 2>/dev/null && continue
    rssh "[ -e $TMDBH/$L/$f ] && { [ -e $TMDBH/$L/$f.avant-af3 ] || cp -p $TMDBH/$L/$f $TMDBH/$L/$f.avant-af3; }; cat > $TMDBH/$L/$f.claude-new && mv -f $TMDBH/$L/$f.claude-new $TMDBH/$L/$f; rm -f $TMDBH/$L/${f%/*}/__pycache__/$(basename "${f%.py}").*" < "$d/$L/$f"; n=1
  done
  return $n
}
tmdbh_relancer() {   # relance le service de TMDb Helper (le code du moniteur est en mémoire) ; hors lecture seulement
  au_repos || { echo "  lecture démarrée : service TMDb Helper NON relancé (effet au prochain démarrage de Kodi)"; return 0; }
  rpc '{"jsonrpc":"2.0","method":"Addons.SetAddonEnabled","params":{"addonid":"plugin.video.themoviedb.helper","enabled":false},"id":1}' >/dev/null; sleep 3
  rpc '{"jsonrpc":"2.0","method":"Addons.SetAddonEnabled","params":{"addonid":"plugin.video.themoviedb.helper","enabled":true},"id":1}' >/dev/null; sleep 5
  echo "  TMDb Helper : service relancé (code rechargé)"
}

# design_tv verif_local|patch_local|retour_local : patchs DTV du design TV (design-tv-20261222) POSÉS ET VÉRIFIÉS À L'ÉCRAN, listés dans
# kit/af3-patchs/design-tv-poses.txt par scripts/design-tv-20261222.py (une ligne « nom|script|fichiers » par patch) ; fichier vide ou absent = rien.
# Les rangées, menus et réglages du design TV ne sont pas des fichiers du skin : une mise à jour du skin ne les efface pas.
design_tv() {
  local f=$KIT/af3-patchs/design-tv-poses.txt l nom sc fs x args lignes=()
  [[ -f $f ]] || return 0
  mapfile -t lignes < <(grep -v -e '^#' -e '^$' "$f" || true)
  [[ ${#lignes[@]} -gt 0 ]] || return 0
  if [[ $1 == retour_local ]]; then mapfile -t lignes < <(printf '%s\n' "${lignes[@]}" | tac); fi
  for l in "${lignes[@]}"; do
    IFS='|' read -r nom sc fs <<<"$l"; args=()
    IFS=',' read -ra x <<<"$fs"; for f in "${x[@]}"; do args+=("$SKIN/1080i/$f"); done
    "$1" "design TV : $nom" "$PILE/$sc" "${args[@]}"
  done
}

# verif_local NOM SCRIPT FICHIER [FICHIER2] : LECTURE SEULE, mode « verifier » du script du kit sur une copie locale des fichiers.
verif_local() {
  local nom=$1 sc=$2; shift 2; local f locaux=() i=0 etat
  for f in "$@"; do rssh "cat $f" </dev/null > "$TMP/vl$i.xml"; locaux+=("$TMP/vl$i.xml"); i=$((i+1)); done
  etat=$(python3 -I "$sc" verifier "${locaux[@]}" 2>&1 || true)
  if [[ $etat == *present* && $etat != *absent* ]]; then ok "$nom"; else ecart "$nom : $etat (af3-patchs.sh --appliquer)"; fi
}

# retour_local NOM SCRIPT FICHIER [FICHIER2] : mode « retour » du script du kit sur des copies ; renvoyé seulement si le fichier change.
retour_local() {
  local nom=$1 sc=$2; shift 2; local f locaux=() i=0 n=0
  for f in "$@"; do rssh "cat $f" </dev/null > "$TMP/rl$i.xml"; cp -p "$TMP/rl$i.xml" "$TMP/rl$i.avant"; locaux+=("$TMP/rl$i.xml"); i=$((i+1)); done
  python3 -I "$sc" retour "${locaux[@]}" >/dev/null || { echo "  $nom : échec du retour sur copie, rien envoyé"; return 0; }
  i=0; for f in "$@"; do
    if ! cmp -s "$TMP/rl$i.xml" "$TMP/rl$i.avant"; then rssh "cat > $f.claude-new && mv -f $f.claude-new $f" < "$TMP/rl$i.xml"; n=$((n+1)); fi
    i=$((i+1)); done
  if [[ $n -gt 0 ]]; then echo "  $nom : retiré"; skin_change=1; else echo "  $nom : absent, rien à retirer"; fi
}

retour() {
  local skin_change=0
  if [[ $QUOI == regles || $QUOI == tout ]]; then
    local a; for a in "${ADDONS[@]}"; do rssh "sqlite3 $DB \"delete from update_rules where addonID='$a' and updateRule=1\"" </dev/null; done
    echo "  règles retirées : mise à jour automatique réactivée (effet au prochain démarrage de Kodi)"
  fi
  if [[ $QUOI == skin || $QUOI == tout ]]; then
    rssh 'python3 -I - retour' < "$KIT/skin-dispo/patch-skin.py"
    rssh 'python3 -I - retour' < "$KIT/skin-demandes/patch-skin.py"
    rssh "F=$SKIN/language/resource.language.fr_fr/strings.po; [ -e \$F.avant-francais ] && cp -p \$F.avant-francais \$F && echo '  strings.po d avant remis'" </dev/null || true
    skin_change=1
  fi
  if [[ $QUOI == maison || $QUOI == uiux || $QUOI == tout ]]; then   # la pastille se retire AVANT la provenance (elle s'appuie dessus)
    design_tv retour_local   # design TV (22/12) : retirée la première (elle s'appuie sur la pastille, la provenance et V3)
    retour_local "pastille de disponibilité A/H" "$KIT/af3-patchs/patch-pastille.py" "$SKIN/1080i/Includes_Layouts.xml" "$SKIN/1080i/DialogVideoInfo.xml"
  fi
  if [[ $QUOI == maison || $QUOI == tout ]]; then
    retour_local "provenance A/H" "$KIT/skin-provenance/patch-provenance.py" "$SKIN/1080i/Includes_Layouts.xml" "$SKIN/1080i/DialogVideoInfo.xml"
    retour_local "bande-annonce plein écran" "$KIT/ba-plein-ecran/patch-ba.py" "$SKIN/1080i/Custom_1123_Dialog_Trailer.xml"
    retour_local "séance au départ du film" "$KIT/seance-depart/patch-lecture.py" "$SKIN/1080i/Includes_Actions.xml"
    retour_local "logos de studios" "$KIT/v3-logos/patch-logos.py" "$SKIN/1080i/Includes_Images.xml"
  fi
  [[ $QUOI == maison || $QUOI == uiux || $QUOI == tout ]] && uiux_patchs retour_local
  if [[ $QUOI == tmdbh || $QUOI == tout ]]; then
    if tmdbh_poser retour; then echo "  TMDb Helper (TMDBH-FR) : absent, rien à retirer"; else echo "  TMDb Helper (TMDBH-FR) : retiré"; tmdbh_relancer; fi
  fi
  [[ $skin_change == 1 ]] && recharger
  return 0
}

case $MODE in
  --verifier) verifier; echo "== bilan : $ECARTS écart(s)"; [[ $ECARTS == 0 ]] ;;
  --simuler) appliquer 0 ;;
  --appliquer) prendre_verrou; sauvegarder; appliquer 1; echo "== contrôle"; verifier; echo "== bilan : $ECARTS écart(s)"; [[ $ECARTS == 0 ]] ;;
  --retour) prendre_verrou; sauvegarder; retour ;;
esac
