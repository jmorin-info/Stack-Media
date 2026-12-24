#!/usr/bin/env bash
# v2-kodi-blocs.sh : mise en œuvre côté box de la vague V2 (18/12/2026), par blocs courts.
#
# Usage : v2-kodi-blocs.sh --simuler|--appliquer|--retour BLOC [DOSSIER_SAUVEGARDE pour --retour]
# Blocs :
#   addons       plugin.video.mes.demandes 1.4.0 (V2-02 reprendre, REV-04 menu, REV-06 nouveaux) et
#                plugin.video.mes.suggestions 1.2.0 (V2-03 type de contenu, REV-01 enveloppe, REV-05 Ma liste, tuiles des hubs)
#   accueil      V2-01 / REV-07 : 14 + 1 rangées, hubs 1101/1102 complétés, Spotlight local à 20 s (skinvariables + buildtemplate)
#   recherche    V2-08 : plugin.program.autocompletion activé (fournisseur et langue réglés)
#   saut         service.reperes.saut 1.0.0 (« Passer l'intro / le récap », « Épisode / Film suivant » d'après /api/reperes, 19/12) : nouvel add-on
#   telecommande V2-07 : touche rouge = menu contextuel (profiles/home/keymaps), menu TMDb Helper réduit ; V2-10 : Up Next, coucher 23 h
# Garde-fous : hostname + os-release CoreELEC, aucune lecture en cours (Player.GetActivePlayers vide), KODI-VERROU absent puis pris
#   (ligne « v2-kodi-blocs … ») seulement pendant l'écriture, copie datée sur la box (/storage/backup-claude-<TS>-v2-<bloc>/) et sur la
#   station (sauvegardes/mise-en-oeuvre-20261218/V2b-<bloc>-<TS>/). Aucune commande CEC, aucun changement de profil, aucun Clean,
#   aucun redémarrage de Kodi, aucune lecture. Secrets : SSH_ASKPASS (fichier 600 en /dev/shm), jamais affichés.
set -euo pipefail
umask 077
PILE=/srv/media-stack; KIT=$PILE/plan/am6b/kit; V2=$KIT/v2-accueil
VERROU=$PILE/KODI-VERROU
MODE=${1:-}; BLOC=${2:-}; RET=${3:-}
case $MODE in --simuler|--appliquer|--retour) ;; *) echo "usage : $0 --simuler|--appliquer|--retour addons|accueil|recherche|telecommande|saut|seance [dossier]" >&2; exit 2;; esac
case $BLOC in addons|accueil|recherche|telecommande|saut|seance) ;; *) echo "bloc inconnu : $BLOC" >&2; exit 2;; esac
[[ $MODE == --retour && -z $RET ]] && { echo "--retour exige le dossier de sauvegarde station" >&2; exit 2; }
TS=$(date +%Y%m%d-%H%M%S)
sec() { grep -m1 "^$1=" "$PILE/secrets/$2" | cut -d= -f2- | tr -d '\r\n'; }
TMP=$(mktemp -d /dev/shm/v2-kodi-blocs.XXXXXX); chmod 700 "$TMP"
PRIS=0
fin() { local rc=$?; [[ $PRIS == 1 ]] && grep -q '^v2-kodi-blocs' "$VERROU" 2>/dev/null && rm -f "$VERROU" && echo "verrou levé"; rm -rf "$TMP"; exit $rc; }
trap fin EXIT
sec COREELEC_PASSWORD media.env > "$TMP/pw"; chmod 600 "$TMP/pw"; printf '#!/bin/sh\ncat %s\n' "$TMP/pw" > "$TMP/ap"; chmod 700 "$TMP/ap"
printf 'user = "%s:%s"\n' "$(sec KODI_WEB_USER apps.env)" "$(sec KODI_WEB_PASSWORD apps.env)" > "$TMP/curl"; chmod 600 "$TMP/curl"
H=$(sec COREELEC_HOST media.env)
rssh() { SSH_ASKPASS=$TMP/ap SSH_ASKPASS_REQUIRE=force ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=accept-new \
  -o UserKnownHostsFile=$PILE/config/kodi-ssh/known_hosts -o PubkeyAuthentication=no -o PreferredAuthentications=password,keyboard-interactive \
  -o NumberOfPasswordPrompts=1 -o LogLevel=ERROR -o ControlMaster=auto -o "ControlPath=$TMP/cm" -o ControlPersist=120 root@"$H" "$@"; }
rpc() { curl -s -m 20 -K "$TMP/curl" -H 'Content-Type: application/json' -d "$1" "http://$H:8080/jsonrpc"; }
die() { echo "ERREUR : $*" >&2; exit 1; }
lecture_vide() { rpc '{"jsonrpc":"2.0","id":1,"method":"Player.GetActivePlayers"}' | grep -q '"result":\[\]'; }
# 19/12 (consigne de l'orchestrateur après 11:38) : personne ne navigue depuis 120 s ; buildtemplate seulement écran au repos (analyse UI/UX n° 18)
inactif() { rpc '{"jsonrpc":"2.0","id":1,"method":"XBMC.GetInfoBooleans","params":{"booleans":["System.IdleTime(120)"]}}' | grep -q '"System.IdleTime(120)":true'; }
# UIUX-18 (lot skin-patchs 19/12) : TV éteinte = sortie HDMI débranchée (hpd_state 0) ; une TV LG en veille CEC peut garder hpd_state à 1,
# c'est alors l'économiseur ou les 10 min sans appui qui comptent.
tv_eteinte() { [[ $(rssh 'cat /sys/class/amhdmitx/amhdmitx0/hpd_state 2>/dev/null' </dev/null) == 0 ]]; }
ecran_au_repos() { lecture_vide && { rpc '{"jsonrpc":"2.0","id":1,"method":"XBMC.GetInfoBooleans","params":{"booleans":["System.ScreenSaverActive","System.IdleTime(600)"]}}' | grep -q '":true' || tv_eteinte; }; }   # revue-pm I-3 : jamais « au repos » pendant une lecture

[[ $(rssh hostname </dev/null) == CoreELEC ]] && rssh 'grep -qi "^NAME=\"CoreELEC\"" /etc/os-release' </dev/null || die "hôte $H non CoreELEC : arrêt"
echo "cible : CoreELEC confirmé"
P=/storage/.kodi/userdata/profiles/home
N=$P/addon_data/script.skinvariables/nodes/skin.arctic.fuse.3
DYN=$P/addon_data/script.skinvariables/nodes/dynamic
PL=$P/playlists/video
ADD=/storage/.kodi/addons
JSONS=(skinvariables-shortcut-homewidgets.json skinvariables-shortcut-1101widgets.json skinvariables-shortcut-1102widgets.json skinvariables-shortcut-powermenu.json)
XSP=(kit-image-son-exception.xsp kit-series-animes.xsp kit-films-dessins-animes-multi.xsp kit-films-francais.xsp kit-spotlight-films.xsp)

prendre() {
  lecture_vide || die "lecture en cours : rien n'est écrit"
  inactif || die "quelqu'un navigue (moins de 120 s sans appui) : rien n'est écrit, réessayer plus tard"
  # 19/12 soir : l'appelant qui tient déjà KODI-VERROU (KODI_VERROU_PROPRIO=1, avec le pid d'un processus durable) le garde : ni test ni pose ni levée ici
  if [[ ${KODI_VERROU_PROPRIO:-} == 1 ]]; then [[ -s $VERROU ]] || die "KODI_VERROU_PROPRIO=1 mais KODI-VERROU absent"; echo "verrou de l'appelant conservé"; return 0; fi
  [[ -e $VERROU ]] && die "KODI-VERROU présent ($(cut -c1-60 "$VERROU")) : rien n'est écrit"
  ( set -o noclobber; echo "v2-kodi-blocs $BLOC pid $$ $(date '+%F %T')" > "$VERROU" ) || die "verrou pris entre-temps"
  PRIS=1
  lecture_vide || die "lecture démarrée : abandon"
  echo "verrou pris"
}
sauver() {   # $@ : chemins absolus sur la box
  BB=/storage/backup-claude-$TS-v2-$BLOC
  # un chemin absent (réglages jamais créés) est noté dans ABSENTS.txt, archivé lui aussi : tar n'est jamais vide (correctif 19/12)
  rssh "mkdir -p $BB && L=''; : > $BB/ABSENTS.txt; for f in $*; do if [ -e \$f ]; then L=\"\$L \$f\"; else echo \$f >> $BB/ABSENTS.txt; fi; done; tar cf $BB/avant.tar $BB/ABSENTS.txt \$L && ls -la $BB" </dev/null
  ST=$PILE/sauvegardes/mise-en-oeuvre-20261218/V2b-$BLOC-$TS; mkdir -p "$ST"
  rssh "cat $BB/avant.tar" </dev/null > "$ST/avant.tar"; tar tf "$ST/avant.tar" > "$ST/avant.liste"
  echo "copie : box $BB ; station $ST ($(wc -l < "$ST/avant.liste") entrées)"
}
reglages() {   # $1 addon, puis clé=valeur… : setSetting via un script Python temporaire (Kodi garde ses réglages en mémoire)
  local a=$1; shift
  { echo "import xbmcaddon"; echo "a = xbmcaddon.Addon('$a')"
    for kv in "$@"; do echo "a.setSetting('${kv%%=*}', '${kv#*=}')"; done; } | rssh "cat > /storage/.kodi/userdata/v2b-reglages.py"
  # correctif 19/12 : Kodi refuse RunScript depuis /storage/.kodi/temp (« does not exist ») ; userdata fonctionne
  rssh 'kodi-send --action="RunScript(/storage/.kodi/userdata/v2b-reglages.py)" >/dev/null; sleep 4; rm -f /storage/.kodi/userdata/v2b-reglages.py' </dev/null
}
lire_reglage() { rssh "grep -o '<setting id=\"$2\"[^<]*' $P/addon_data/$1/settings.xml 2>/dev/null | sed 's/.*>//'" </dev/null; }
recharger_addon() {
  rpc "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"Addons.SetAddonEnabled\",\"params\":{\"addonid\":\"$1\",\"enabled\":false}}" >/dev/null; sleep 2
  rpc "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"Addons.SetAddonEnabled\",\"params\":{\"addonid\":\"$1\",\"enabled\":true}}" >/dev/null
}
version() { rpc "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"Addons.GetAddonDetails\",\"params\":{\"addonid\":\"$1\",\"properties\":[\"version\",\"enabled\"]}}" | python3 -c 'import json,sys;a=json.load(sys.stdin)["result"]["addon"];print(a["addonid"],a["version"],"actif" if a["enabled"] else "inactif")'; }

case "$MODE:$BLOC" in
--simuler:addons)
  for a in plugin.video.mes.demandes plugin.video.mes.suggestions; do version $a; echo "  kit : $(grep -o 'version="[0-9.]*"' $KIT/$a/addon.xml | sed -n 2p)"; done ;;
--appliquer:addons)
  prendre; sauver $ADD/plugin.video.mes.demandes $ADD/plugin.video.mes.suggestions
  for a in plugin.video.mes.demandes plugin.video.mes.suggestions; do
    tar -C $KIT --exclude=__pycache__ -cf - $a | rssh "tar -C $ADD -xf - && rm -rf $ADD/$a/__pycache__ && chmod -R go-w $ADD/$a"
  done
  rssh 'kodi-send --action="UpdateLocalAddons" >/dev/null; sleep 5' </dev/null
  for a in plugin.video.mes.demandes plugin.video.mes.suggestions; do recharger_addon $a; done; sleep 3
  for a in plugin.video.mes.demandes plugin.video.mes.suggestions; do version $a; done ;;
--retour:addons)
  prendre; tar -C "$TMP" -xf "$RET/avant.tar"
  for a in plugin.video.mes.demandes plugin.video.mes.suggestions; do
    tar -C "$TMP/storage/.kodi/addons" -cf - $a | rssh "rm -rf $ADD/$a && tar -C $ADD -xf -"
  done
  rssh 'kodi-send --action="UpdateLocalAddons" >/dev/null; sleep 5' </dev/null
  for a in plugin.video.mes.demandes plugin.video.mes.suggestions; do recharger_addon $a; version $a; done ;;
--simuler:accueil)
  for j in "${JSONS[@]}"; do rssh "cat $N/$j" </dev/null > "$TMP/$j"; echo "== $j : box $(python3 -c 'import json,sys;print(len(json.load(open(sys.argv[1]))))' "$TMP/$j") -> kit $(python3 -c 'import json,sys;print(len(json.load(open(sys.argv[1]))))' "$V2/$j") rangées"; done
  echo "AutoScrollTime : $(rssh "grep -o '<setting id=\"AutoScrollTime\"[^<]*' $P/addon_data/skin.arctic.fuse.3/settings.xml | sed 's/.*>//'" </dev/null) -> 20s" ;;
--appliquer:accueil)
  for j in "${JSONS[@]}"; do python3 -m json.tool "$V2/$j" >/dev/null || die "JSON invalide : $j"; done
  prendre
  sauver $(printf "$N/%s " "${JSONS[@]}") $DYN/spotlight-recents.json $(printf "$PL/%s " "${XSP[@]}") $P/addon_data/skin.arctic.fuse.3/settings.xml
  for x in "${XSP[@]}"; do rssh "cat > $PL/$x.claude-new && mv $PL/$x.claude-new $PL/$x" < "$V2/$x"; done
  rssh "cat > $DYN/spotlight-recents.json.claude-new && mv $DYN/spotlight-recents.json.claude-new $DYN/spotlight-recents.json" < "$V2/spotlight-recents.json"
  for j in "${JSONS[@]}"; do
    rssh "cat > $N/$j.claude-new && mv $N/$j.claude-new $N/$j" < "$V2/$j"
    cmp -s <(rssh "cat $N/$j" </dev/null) "$V2/$j" || die "relecture différente : $j"
  done
  ecran_au_repos || die "écran pas au repos (ni économiseur, ni 10 min sans appui, ni TV éteinte) : fichiers écrits, buildtemplate NON lancé : relancer plus tard"
  rssh 'kodi-send --action="Skin.SetString(AutoScrollTime,20s)" >/dev/null; sleep 1; kodi-send --action="RunScript(script.skinvariables,action=buildtemplate,force=True)" >/dev/null; echo buildtemplate demandé' </dev/null
  sleep 20; echo "écrit : ${#JSONS[@]} JSON, ${#XSP[@]} listes, spotlight-recents.json, AutoScrollTime=20s" ;;
--retour:accueil)
  prendre; tar -C "$TMP" -xf "$RET/avant.tar"
  for f in $(tar tf "$RET/avant.tar" | grep -v '/$' | grep -v 'skin.arctic.fuse.3/settings.xml'); do rssh "cat > /$f.claude-new && mv /$f.claude-new /$f" < "$TMP/$f"; done
  for x in "${XSP[@]}"; do grep -q "$x" "$RET/avant.liste" || rssh "rm -f $PL/$x" </dev/null; done
  # UIUX-18 : le --retour aussi ne reconstruit l'accueil que devant un écran au repos (économiseur, 10 min sans appui ou TV éteinte)
  ecran_au_repos || die "écran pas au repos : fichiers d'avant remis, buildtemplate NON lancé : relancer --retour accueil $RET plus tard"
  rssh 'kodi-send --action="Skin.SetString(AutoScrollTime,)" >/dev/null; kodi-send --action="RunScript(script.skinvariables,action=buildtemplate,force=True)" >/dev/null' </dev/null
  echo "accueil d'avant remis (AutoScrollTime vide = 12 s)" ;;
--simuler:saut)
  version service.reperes.saut || echo "service.reperes.saut : non installé" ; echo "  kit : $(grep -o 'version="[0-9.]*"' $KIT/service.reperes.saut/addon.xml | sed -n 2p)" ;;
--appliquer:saut)
  prendre; sauver $ADD/service.reperes.saut $P/addon_data/service.reperes.saut
  tar -C $KIT --exclude=__pycache__ -cf - service.reperes.saut | rssh "rm -rf $ADD/service.reperes.saut && tar -C $ADD -xf - && rm -rf $ADD/service.reperes.saut/__pycache__ && chmod -R go-w $ADD/service.reperes.saut"
  rssh 'kodi-send --action="UpdateLocalAddons" >/dev/null; sleep 5' </dev/null
  rpc '{"jsonrpc":"2.0","id":1,"method":"Addons.SetAddonEnabled","params":{"addonid":"service.reperes.saut","enabled":true}}' >/dev/null; sleep 4
  version service.reperes.saut
  rssh 'grep -a "service.reperes.saut" /storage/.kodi/temp/kodi.log | tail -3' </dev/null ;;
--retour:saut)
  prendre
  rpc '{"jsonrpc":"2.0","id":1,"method":"Addons.SetAddonEnabled","params":{"addonid":"service.reperes.saut","enabled":false}}' >/dev/null; sleep 2
  rssh "rm -rf $ADD/service.reperes.saut $P/addon_data/service.reperes.saut" </dev/null
  rssh 'kodi-send --action="UpdateLocalAddons" >/dev/null' </dev/null; echo "service.reperes.saut retiré" ;;
--simuler:seance)
  version service.seance.cinema; echo "  kit : $(grep -o 'version="[0-9.]*"' $KIT/service.seance.cinema/addon.xml | sed -n 2p)" ;;
--appliquer:seance)
  prendre; sauver $ADD/service.seance.cinema $P/addon_data/service.seance.cinema /storage/.kodi/addons/skin.arctic.fuse.3/1080i/Includes_Actions.xml
  tar -C $KIT --exclude=__pycache__ --exclude=INSTALLATION.md -cf - service.seance.cinema | rssh "tar -C $ADD -xf - && rm -rf $ADD/service.seance.cinema/__pycache__ && chmod -R go-w $ADD/service.seance.cinema"
  rssh 'kodi-send --action="UpdateLocalAddons" >/dev/null; sleep 5' </dev/null
  recharger_addon service.seance.cinema; sleep 3; version service.seance.cinema
  IA=/storage/.kodi/addons/skin.arctic.fuse.3/1080i/Includes_Actions.xml
  rssh "cat $IA" </dev/null > "$TMP/ia.xml"; cp "$TMP/ia.xml" "$TMP/ia.avant"
  python3 -I $KIT/seance-depart/patch-lecture.py appliquer "$TMP/ia.xml" >/dev/null
  if cmp -s "$TMP/ia.xml" "$TMP/ia.avant"; then echo "patch séance (fiche d'épisode) : déjà à jour"
  else
    rssh "cat > $IA.claude-new && mv -f $IA.claude-new $IA" < "$TMP/ia.xml"; echo "patch séance : ligne « épisode » posée dans Includes_Actions.xml"
    if [[ ${KODI_SANS_RELOAD:-} == 1 ]]; then echo "ReloadSkin laissé à l'appelant (KODI_SANS_RELOAD=1)"; elif ecran_au_repos; then rssh 'kodi-send --action="ReloadSkin()" >/dev/null 2>&1' </dev/null; echo "ReloadSkin demandé (écran au repos)"; else echo "écran pas au repos : ReloadSkin NON fait (le patch agira au prochain chargement du skin)"; fi
  fi ;;
--retour:seance)
  prendre; tar -C "$TMP" -xf "$RET/avant.tar"
  tar -C "$TMP/storage/.kodi/addons" -cf - service.seance.cinema | rssh "rm -rf $ADD/service.seance.cinema && tar -C $ADD -xf -"
  rssh "cat > /storage/.kodi/addons/skin.arctic.fuse.3/1080i/Includes_Actions.xml.claude-new && mv -f /storage/.kodi/addons/skin.arctic.fuse.3/1080i/Includes_Actions.xml.claude-new /storage/.kodi/addons/skin.arctic.fuse.3/1080i/Includes_Actions.xml" < "$TMP/storage/.kodi/addons/skin.arctic.fuse.3/1080i/Includes_Actions.xml" 2>/dev/null || true
  rssh 'kodi-send --action="UpdateLocalAddons" >/dev/null' </dev/null; recharger_addon service.seance.cinema ;;
--simuler:recherche)
  version plugin.program.autocompletion; echo "fournisseur : $(lire_reglage plugin.program.autocompletion autocomplete_provider) (défaut Google)" ;;
--appliquer:recherche)
  prendre; sauver $P/addon_data/plugin.program.autocompletion
  rpc '{"jsonrpc":"2.0","id":1,"method":"Addons.SetAddonEnabled","params":{"addonid":"plugin.program.autocompletion","enabled":true}}' >/dev/null; sleep 2
  reglages plugin.program.autocompletion autocomplete_provider=${FOURNISSEUR:-Google} autocomplete_lang=fr autocomplete_lang_local=fr
  version plugin.program.autocompletion; echo "fournisseur : $(lire_reglage plugin.program.autocompletion autocomplete_provider)" ;;
--retour:recherche)
  prendre
  rpc '{"jsonrpc":"2.0","id":1,"method":"Addons.SetAddonEnabled","params":{"addonid":"plugin.program.autocompletion","enabled":false}}' >/dev/null
  version plugin.program.autocompletion ;;
--simuler:telecommande)
  rssh "ls -la $P/keymaps /storage/.kodi/userdata/keymaps" </dev/null
  for k in contextmenu_add_to_library contextmenu_sync_options contextmenu_modify_artwork contextmenu_make_node; do echo "$k=$(lire_reglage plugin.video.themoviedb.helper $k) -> false"; done
  for k in bedtimeEnabled bedtimeHour bedtimeMinute; do echo "$k=$(lire_reglage service.upnext $k)"; done ;;
--appliquer:telecommande)
  prendre; sauver $P/keymaps $P/addon_data/plugin.video.themoviedb.helper/settings.xml $P/addon_data/service.upnext/settings.xml
  rssh "mkdir -p $P/keymaps && cat > $P/keymaps/remote.xml.claude-new && mv $P/keymaps/remote.xml.claude-new $P/keymaps/remote.xml" < "$V2/remote.xml"
  rssh 'kodi-send --action="Action(reloadkeymaps)" >/dev/null' </dev/null
  reglages plugin.video.themoviedb.helper contextmenu_add_to_library=false contextmenu_sync_options=false contextmenu_modify_artwork=false contextmenu_make_node=false
  reglages service.upnext bedtimeEnabled=true bedtimeHour=23 bedtimeMinute=0
  for k in contextmenu_add_to_library contextmenu_sync_options contextmenu_modify_artwork contextmenu_make_node; do echo "$k=$(lire_reglage plugin.video.themoviedb.helper $k)"; done
  for k in bedtimeEnabled bedtimeHour bedtimeMinute; do echo "$k=$(lire_reglage service.upnext $k)"; done ;;
--retour:telecommande)
  prendre; rssh "rm -f $P/keymaps/remote.xml" </dev/null; rssh 'kodi-send --action="Action(reloadkeymaps)" >/dev/null' </dev/null
  reglages plugin.video.themoviedb.helper contextmenu_add_to_library=true contextmenu_sync_options=true contextmenu_modify_artwork=true contextmenu_make_node=true
  reglages service.upnext bedtimeEnabled=false
  echo "touche rouge retirée, menu TMDb Helper complet, coucher Up Next désactivé" ;;
esac
