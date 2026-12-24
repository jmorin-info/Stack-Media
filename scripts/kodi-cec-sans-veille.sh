#!/usr/bin/env bash
# kodi-cec-sans-veille.sh : supprime la mise en veille de l'AM6B+ et tout pilotage d'alimentation croisé TV <-> box (décision de jmorin, 14/12/2026).
#
#   kodi-cec-sans-veille.sh --simuler                   lecture seule : valeurs actuelles et valeurs prévues (aucune écriture, Kodi non touché)
#   kodi-cec-sans-veille.sh --appliquer [--attendre N]  sauvegarde, arrêt de Kodi, écriture de peripheral_data/cec_CEC_Adapter.xml (profil actif
#                                                       ET profil maître), redémarrage de Kodi, relecture. --attendre N : patiente jusqu'à N minutes
#                                                       qu'aucune lecture ne soit en cours et que KODI-VERROU soit libre (sinon sortie 3, rien écrit)
#   kodi-cec-sans-veille.sh --retour [AAAAMMJJ-HHMMSS]  remet les fichiers CEC de la sauvegarde (la dernière par défaut) et relance Kodi
#
# Règles de la maison respectées : verrou /srv/media-stack/KODI-VERROU (pose atomique, levé en sortie), jamais d'écriture pendant une lecture,
#   aucune commande CEC envoyée par ce script (réglages seulement ; l'arrêt/relance de Kodi est le seul moment où libcec peut parler :
#   « Inactive source » à l'arrêt est justement désactivé ici), cible vérifiée (hostname CoreELEC + os-release) avant toute écriture,
#   sauvegarde avant (box : /storage/.claude-cec-avant-<horodatage>/ ; station : sauvegardes/kodi-<horodatage>-cec-sans-veille/).
# Secrets : jamais affichés (mot de passe SSH par SSH_ASKPASS sur fichier 600 en /dev/shm ; identifiants Kodi par curl -K sur l'entrée standard).
#
# Valeurs écrites (identifiants des réglages libcec de Kodi 21 ; 36028 = « Ignorer », 231 = « Aucun ») :
#   standby_pc_on_tv_standby = 36028   quand la TV s'éteint : Ignorer (avant : 13011 « Mettre en veille » = la box suivait la TV)
#   standby_tv_on_pc_standby = 0       la box ne met plus la TV en veille quand Kodi se met en veille / s'arrête (avant : 1)
#   standby_devices          = 231     appareils à mettre en veille : Aucun (avant : 36037 « TV »)
#   wake_devices             = 231     appareils à allumer au démarrage : Aucun (déjà le cas)
#   send_inactive_source     = 0       plus de commande « source inactive » à l'arrêt de Kodi (avant : 1)
#   cec_wake_screensaver     = 0       plus de réveil de la TV à la sortie de l'économiseur (avant : 1)
#   cec_standby_screensaver  = 0       pas de mise en veille des appareils à l'activation de l'économiseur (déjà le cas)
#   activate_on_activity     = 0       (profil actif ; déjà le cas)
#   wakeup_cec_active_route / wakeup_cec_auto_power / wakeup_cec_streaming = 0   la TV ne rallume plus la box (avant : 1, 1, 1)
# Conservés : activate_source = 1 (basculement de source au démarrage de Kodi) et pause_or_stop_playback_on_deactivate = 36045 (« Mettre la lecture en pause »
#   quand on change de source : choix sûr, rien n'est arrêté).
# Côté Kodi : powermanagement.shutdowntime = 0 (aucune extinction sur inactivité) et économiseur noir 5 min sont contrôlés par JSON-RPC (lecture seule).
set -euo pipefail
umask 077

PILE=/srv/media-stack
SECRETS=$PILE/secrets
TS=$(date +%Y%m%d-%H%M%S)
SAUV=$PILE/sauvegardes
VERROU=$PILE/KODI-VERROU
UD=/storage/.kodi/userdata
FICHIERS=("$UD/profiles/home/peripheral_data/cec_CEC_Adapter.xml" "$UD/peripheral_data/cec_CEC_Adapter.xml")
VALEURS=(standby_pc_on_tv_standby=36028 standby_tv_on_pc_standby=0 standby_devices=231 wake_devices=231 send_inactive_source=0
         cec_wake_screensaver=0 cec_standby_screensaver=0 activate_on_activity=0
         wakeup_cec_active_route=0 wakeup_cec_auto_power=0 wakeup_cec_streaming=0)

MODE=""; ATTENDRE=0; HORO=""
args=("$@"); i=0
while (( i < ${#args[@]} )); do
  a=${args[i]}
  case $a in
    --simuler|--appliquer|--retour) [[ -z $MODE ]] || { echo "un seul mode" >&2; exit 2; }; MODE=$a ;;
    --attendre) i=$((i+1)); ATTENDRE=${args[i]:-0}; [[ $ATTENDRE =~ ^[0-9]+$ ]] || { echo "--attendre N (minutes)" >&2; exit 2; } ;;
    [0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]-[0-9][0-9][0-9][0-9][0-9][0-9]) HORO=$a ;;
    *) echo "usage : $0 --simuler | --appliquer [--attendre N] | --retour [AAAAMMJJ-HHMMSS]" >&2; exit 2 ;;
  esac
  i=$((i+1))
done
[[ -n $MODE ]] || { echo "usage : $0 --simuler | --appliquer [--attendre N] | --retour [AAAAMMJJ-HHMMSS]" >&2; exit 2; }

etape() { printf '\n== %s\n' "$*"; }
info()  { printf '  %s\n' "$*"; }
die()   { printf 'ERREUR : %s\n' "$*" >&2; exit 1; }
sec()   { grep -m1 "^$1=" "$SECRETS/$2" 2>/dev/null | cut -d= -f2- | tr -d '\r\n' || true; }

TMP=$(mktemp -d /dev/shm/kodi-cec.XXXXXX); chmod 700 "$TMP"
VERROU_PRIS=0; KODI_ARRETE=0; H=""
nettoyer() {
  local rc=$?
  if [[ $KODI_ARRETE == 1 ]]; then echo "!! Kodi était arrêté par ce script : redémarrage" >&2; rssh "systemctl start kodi" || echo "!! redémarrage impossible : « systemctl start kodi » sur la box" >&2; fi
  if [[ $VERROU_PRIS == 1 ]] && grep -q '^agent cec-sans-veille' "$VERROU" 2>/dev/null; then rm -f "$VERROU"; fi
  rm -rf "$TMP"; exit $rc
}
trap nettoyer EXIT

for t in ssh curl jq sed; do command -v "$t" >/dev/null || die "outil manquant : $t"; done
sec COREELEC_PASSWORD media.env > "$TMP/pw"; [[ -s $TMP/pw ]] || die "secret manquant : COREELEC_PASSWORD"
printf '#!/bin/sh\ncat %s\n' "$TMP/pw" > "$TMP/ap"; chmod 700 "$TMP/ap"
KODI_USER=$(sec KODI_WEB_USER apps.env); KODI_PASS=$(sec KODI_WEB_PASSWORD apps.env)
[[ -n $KODI_USER && -n $KODI_PASS ]] || die "secrets Kodi (KODI_WEB_USER/PASSWORD) manquants"

mkdir -p "$PILE/config/kodi-ssh"; chmod 700 "$PILE/config/kodi-ssh"
rssh() { SSH_ASKPASS="$TMP/ap" SSH_ASKPASS_REQUIRE=force ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=accept-new \
  -o "UserKnownHostsFile=$PILE/config/kodi-ssh/known_hosts" -o PubkeyAuthentication=no -o PreferredAuthentications=password,keyboard-interactive \
  -o NumberOfPasswordPrompts=1 -o LogLevel=ERROR "root@$H" "$@" </dev/null; }
rpc() { printf 'user = "%s:%s"\n' "$KODI_USER" "$KODI_PASS" | curl -s -m 10 -K - -H 'Content-Type: application/json' -d "$1" "http://$H:8080/jsonrpc" 2>/dev/null || true; }
ssh_ok() { timeout 4 bash -c "exec 3<>/dev/tcp/$1/22" 2>/dev/null; }

etape "Accès à la box"
for c in "$(sec COREELEC_HOST media.env)" "$(sec COREELEC_HOST_SECOURS media.env)"; do [[ -n $c ]] && ssh_ok "$c" && { H=$c; break; }; done   # secours facultatif (vide par défaut)
[[ -n $H ]] || { info "box injoignable (veille ?) : rien n'a été fait"; [[ $MODE == --simuler ]] && exit 0 || exit 3; }
[[ $(rssh hostname) == CoreELEC ]] || die "l'hôte $H n'est pas la CoreELEC attendue : arrêt"
rssh "grep -qi coreelec /etc/os-release" || die "os-release non CoreELEC : arrêt"
info "box $H : hostname CoreELEC, os-release CoreELEC vérifiés"

lire_valeur() { rssh "sed -n 's/.*<setting id=\"$1\" value=\"\\([^\"]*\\)\".*/\\1/p' '$2' 2>/dev/null | head -1"; }
etat_lecture() { rpc '{"jsonrpc":"2.0","method":"Player.GetActivePlayers","id":1}' | jq -r 'if .result then (.result|length) else "?" end' 2>/dev/null || echo "?"; }

afficher_valeurs() {   # afficher_valeurs : tableau avant -> prévu pour chaque fichier
  local f kv id v cur
  for f in "${FICHIERS[@]}"; do
    info "$f"
    rssh "[ -f '$f' ]" || { info "   (absent)"; continue; }
    for kv in "${VALEURS[@]}"; do id=${kv%%=*}; v=${kv#*=}; cur=$(lire_valeur "$id" "$f"); printf '    %-28s actuel=%-6s prévu=%s%s\n' "$id" "${cur:-absent}" "$v" "$([[ ${cur:-} == "$v" ]] && echo ' (déjà bon)')"; done
  done
}
controle_kodi() {
  local k v
  for k in powermanagement.shutdowntime powermanagement.displaysoff screensaver.mode screensaver.time; do
    v=$(rpc "{\"jsonrpc\":\"2.0\",\"method\":\"Settings.GetSettingValue\",\"params\":{\"setting\":\"$k\"},\"id\":1}" | jq -r '.result.value' 2>/dev/null || echo "?")
    info "Kodi $k = $v"
  done
}

if [[ $MODE == --simuler ]]; then
  etape "Simulation (lecture seule)"
  info "lecture en cours : $(etat_lecture) lecteur(s) actif(s) ; verrou : $([[ -e $VERROU ]] && echo "présent ($(cut -c1-60 "$VERROU"))" || echo libre)"
  afficher_valeurs; controle_kodi
  info "[simulation] --appliquer : sauvegarde, arrêt de Kodi, écriture des valeurs ci-dessus, redémarrage, relecture"
  exit 0
fi

# ------------------------------------------------------------------ garde-fous : pas de lecture, verrou libre, puis pose atomique du verrou
etape "Garde-fous (lecture en cours, verrou Kodi)"
fin=$(( $(date +%s) + ATTENDRE*60 ))
while true; do
  lect=$(etat_lecture)
  if [[ $lect == 0 ]] && ( set -o noclobber; echo "agent cec-sans-veille $(date +%FT%T) (réglages CEC sans veille)" > "$VERROU" ) 2>/dev/null; then VERROU_PRIS=1; break; fi
  [[ $lect == 0 ]] && why="verrou tenu par : $(cut -c1-70 "$VERROU" 2>/dev/null)" || why="lecture en cours ou Kodi injoignable (état=$lect)"
  if (( $(date +%s) >= fin )); then info "reporté ($why) : rien n'a été écrit"; exit 3; fi
  info "$(date +%T) attente : $why"; sleep 30
done
info "aucune lecture, verrou pris"

if [[ $MODE == --retour ]]; then
  etape "Retour arrière"
  if [[ -z $HORO ]]; then HORO=$(rssh "ls -1d /storage/.claude-cec-avant-* 2>/dev/null | tail -1" | sed 's#.*avant-##'); fi
  [[ -n $HORO ]] || die "aucune sauvegarde CEC sur la box"
  B=/storage/.claude-cec-avant-$HORO
  rssh "[ -f '$B/home.cec_CEC_Adapter.xml' ] && [ -f '$B/master.cec_CEC_Adapter.xml' ]" || die "sauvegarde incomplète : $B"
  rssh 'systemctl stop kodi; i=0; while pidof kodi.bin >/dev/null 2>&1; do i=$((i+1)); [ $i -gt 40 ] && exit 1; sleep 1; done' || die "Kodi ne s'arrête pas"; KODI_ARRETE=1
  rssh "cp -p '$B/home.cec_CEC_Adapter.xml' '${FICHIERS[0]}' && cp -p '$B/master.cec_CEC_Adapter.xml' '${FICHIERS[1]}'"
  rssh "systemctl start kodi"; KODI_ARRETE=0
  info "fichiers CEC remis depuis $B ; Kodi relancé"; exit 0
fi

# ------------------------------------------------------------------ appliquer
etape "Sauvegardes avant"
B=/storage/.claude-cec-avant-$TS; L=$SAUV/kodi-$TS-cec-sans-veille
rssh "mkdir -p '$B' && cp -p '${FICHIERS[0]}' '$B/home.cec_CEC_Adapter.xml' && cp -p '${FICHIERS[1]}' '$B/master.cec_CEC_Adapter.xml'" || die "sauvegarde sur la box impossible"
mkdir -p "$L"; chmod 700 "$L"
rssh "cat '${FICHIERS[0]}'" > "$L/home.cec_CEC_Adapter.xml"; rssh "cat '${FICHIERS[1]}'" > "$L/master.cec_CEC_Adapter.xml"
[[ -s $L/home.cec_CEC_Adapter.xml && -s $L/master.cec_CEC_Adapter.xml ]] || die "copie station vide"
info "box : $B ; station : $L"
info "retour arrière : $0 --retour $TS"
etape "Valeurs avant"; afficher_valeurs

etape "Arrêt propre de Kodi, écriture, redémarrage"
rssh 'systemctl stop kodi; i=0; while pidof kodi.bin >/dev/null 2>&1; do i=$((i+1)); [ $i -gt 40 ] && exit 1; sleep 1; done' || die "Kodi ne s'arrête pas"
KODI_ARRETE=1; info "Kodi arrêté"
for f in "${FICHIERS[@]}"; do
  for kv in "${VALEURS[@]}"; do
    id=${kv%%=*}; v=${kv#*=}
    # modifie la ligne existante ; réglage absent du fichier = laissé tel quel (valeur par défaut de Kodi)
    rssh "grep -q 'setting id=\"$id\"' '$f' && sed -i 's#\\(<setting id=\"$id\" value=\"\\)[^\"]*\"#\\1$v\"#' '$f' || true"
  done
done
rssh "systemctl start kodi"; KODI_ARRETE=0; info "Kodi redémarré"
ok=0; for n in $(seq 1 40); do sleep 3; [[ $(rpc '{"jsonrpc":"2.0","method":"JSONRPC.Ping","id":1}') == *pong* ]] && { ok=1; break; }; done
[[ $ok == 1 ]] || die "Kodi ne répond pas au JSON-RPC après le redémarrage (vérifier la box)"
info "Kodi répond (JSON-RPC)"

etape "Relecture après redémarrage (les valeurs sont-elles toujours là ?)"
mauvais=0
for f in "${FICHIERS[@]}"; do
  for kv in "${VALEURS[@]}"; do
    id=${kv%%=*}; v=${kv#*=}; cur=$(lire_valeur "$id" "$f")
    [[ -z $cur ]] && continue
    [[ $cur == "$v" ]] || { info "ECART $f : $id = $cur (attendu $v)"; mauvais=$((mauvais+1)); }
  done
done
(( mauvais == 0 )) && info "toutes les valeurs relues sont conformes (profil actif et profil maître)" || die "$mauvais écart(s) : Kodi a réécrit des valeurs ? voir $0 --retour $TS"
controle_kodi
info "journal Kodi depuis le redémarrage (CEC) :"
rssh "grep -i -E 'cec' /storage/.kodi/temp/kodi.log | tail -6 | cut -c1-160" | sed 's/^/    /' || true
