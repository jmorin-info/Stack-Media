#!/usr/bin/env bash
# box-hdmi-garde.sh : pose / retire le service « garde écran noir à l'allumage de la TV » sur la box (22/12/2026, CONFIG-APPLIQUEE § 66).
#   --simuler   rien d'écrit : contrôles (cible CoreELEC, lecture, inactivité), liste de ce qui serait posé
#   --appliquer pose /storage/.config/hdmi-garde.py + system.d/hdmi-garde.service + lien kodi.service.wants (plus multi-user.target : cycle de dépendances, corrigé le 22/12), démarre le service
#               (refuse pendant une lecture, pause comprise, ou si System.IdleTime(120) est faux ; KODI-VERROU pris pendant la pose ;
#               copie datée /storage/backup-claude-<TS>-hdmi-garde/ + sauvegardes/hdmi-garde/<TS>/)
#   --retour    arrête et retire le service et le script (le journal /storage/.kodi/temp/hdmi-garde.log est laissé)
#   --verifier  lecture seule : service actif, activé au boot, dernières lignes du journal
# Ne touche ni Kodi, ni advancedsettings.xml, ni /flash, ni CEC ; aucun redémarrage. Secrets jamais affichés.
set -euo pipefail
umask 077
PILE=/srv/media-stack; KIT=$PILE/plan/am6b/kit/hdmi-garde; VERROU=$PILE/KODI-VERROU; TS=$(date +%Y%m%d-%H%M%S)
MODE=${1:-}; [[ $MODE =~ ^--(simuler|appliquer|retour|verifier)$ && $# -eq 1 ]] || { echo "usage : $0 --simuler|--appliquer|--retour|--verifier" >&2; exit 2; }
sec() { grep -m1 "^$1=" "$PILE/secrets/$2" | cut -d= -f2- | tr -d '\r\n'; }
TMP=$(mktemp -d /dev/shm/hdmig.XXXXXX); chmod 700 "$TMP"; PRIS=0
fin() { local rc=$?; [[ $PRIS == 1 ]] && grep -q '^box-hdmi-garde' "$VERROU" 2>/dev/null && rm -f "$VERROU"; rm -rf "$TMP"; exit $rc; }; trap fin EXIT
sec COREELEC_PASSWORD media.env > "$TMP/pw"; printf '#!/bin/sh\ncat %s\n' "$TMP/pw" > "$TMP/ap"; chmod 700 "$TMP/ap"
printf 'user = "%s:%s"\n' "$(sec KODI_WEB_USER apps.env)" "$(sec KODI_WEB_PASSWORD apps.env)" > "$TMP/curl"
H=$(sec COREELEC_HOST media.env)
SO=(-o ConnectTimeout=8 -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=$PILE/config/kodi-ssh/known_hosts -o PubkeyAuthentication=no -o PreferredAuthentications=password,keyboard-interactive -o NumberOfPasswordPrompts=1 -o LogLevel=ERROR -o ControlMaster=auto -o ControlPath=$TMP/cm -o ControlPersist=120)
rssh() { SSH_ASKPASS=$TMP/ap SSH_ASKPASS_REQUIRE=force ssh "${SO[@]}" root@"$H" "$@"; }
rcp()  { SSH_ASKPASS=$TMP/ap SSH_ASKPASS_REQUIRE=force scp -q "${SO[@]}" "$@"; }
rpc()  { curl -s -m 10 -K "$TMP/curl" -H 'Content-Type: application/json' -d "$1" "http://$H:8080/jsonrpc" || true; }
die()  { echo "ERREUR : $*" >&2; exit 1; }
[[ $(rssh hostname </dev/null) == CoreELEC ]] || die "hôte non CoreELEC"
echo "cible : CoreELEC confirmé"
python3 -I "$KIT/hdmi-garde.py" --essai
bash -n "$0"

garde() {   # lecture et inactivité
  local p i
  p=$(rpc '{"jsonrpc":"2.0","id":1,"method":"Player.GetActivePlayers"}'); [[ $p == *'"result":[]'* ]] || die "lecture en cours (ou Kodi muet) : rien n'est écrit ($p)"
  i=$(rpc '{"jsonrpc":"2.0","id":1,"method":"XBMC.GetInfoBooleans","params":{"booleans":["System.IdleTime(120)"]}}'); [[ $i == *'"System.IdleTime(120)":true'* ]] || die "box active depuis moins de 2 min : rien n'est écrit"
}
case $MODE in
--verifier)
  rssh 'systemctl is-active hdmi-garde; systemctl is-enabled hdmi-garde 2>&1; ls -l /storage/.config/system.d/kodi.service.wants/hdmi-garde.service 2>&1; systemd-analyze verify /storage/.config/system.d/hdmi-garde.service 2>&1 | head -5; journalctl -b -u hdmi-garde --no-pager 2>/dev/null | grep -ci cycle; tail -n 8 /storage/.kodi/temp/hdmi-garde.log 2>&1' </dev/null ;;
--simuler)
  p=$(rpc '{"jsonrpc":"2.0","id":1,"method":"Player.GetActivePlayers"}'); echo "lecteurs : $p"
  echo "ferait : sauvegarde, copie de hdmi-garde.py (-> /storage/.config/), hdmi-garde.service (-> system.d/), lien kodi.service.wants (plus multi-user.target : cycle de dépendances, corrigé le 22/12), systemctl daemon-reload + start" ;;
--appliquer)
  garde
  [[ ! -e $VERROU ]] || die "KODI-VERROU présent"
  echo "box-hdmi-garde $TS" > "$VERROU"; PRIS=1
  B=/storage/backup-claude-$TS-hdmi-garde; mkdir -p "$PILE/sauvegardes/hdmi-garde/$TS"
  rssh "mkdir -p $B; cp -p /storage/.config/hdmi-garde.py /storage/.config/system.d/hdmi-garde.service $B/ 2>/dev/null; true" </dev/null
  rcp "$KIT/hdmi-garde.py" root@"$H":/storage/.config/hdmi-garde.py
  rcp "$KIT/hdmi-garde.service" root@"$H":/storage/.config/system.d/hdmi-garde.service
  rssh 'chmod 755 /storage/.config/hdmi-garde.py; rm -f /storage/.config/system.d/multi-user.target.wants/hdmi-garde.service; mkdir -p /storage/.config/system.d/kodi.service.wants; ln -sf /storage/.config/system.d/hdmi-garde.service /storage/.config/system.d/kodi.service.wants/hdmi-garde.service; systemctl daemon-reload; systemctl restart hdmi-garde; sleep 2; systemctl is-active hdmi-garde; tail -n 3 /storage/.kodi/temp/hdmi-garde.log' </dev/null
  echo "retour arrière : $0 --retour (copies : $B)" ;;
--retour)
  rssh 'systemctl stop hdmi-garde 2>/dev/null; systemctl disable hdmi-garde >/dev/null 2>&1; rm -f /storage/.config/system.d/multi-user.target.wants/hdmi-garde.service /storage/.config/system.d/kodi.service.wants/hdmi-garde.service /storage/.config/system.d/hdmi-garde.service /storage/.config/hdmi-garde.py; systemctl daemon-reload; echo retiré' </dev/null ;;
esac
