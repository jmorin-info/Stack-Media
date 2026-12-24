#!/usr/bin/env bash
# box-bouton-marche.sh : bouton marche = ne rien faire (kit/bouton-marche/zz-bouton-marche-ignorer.xml, couvre <keyboard> et <remote>).
# --simuler | --appliquer | --retour | --verifier. Dépose dans /storage/.kodi/userdata/keymaps/ (profil maître : vaut pour home ET enfants), puis Action(reloadkeymaps).
# Ne change PAS powermanagement.shutdownstate. Gardes : aucune lecture, IdleTime(120), KODI-VERROU, copie datée. Retour : --retour (supprime le fichier + reloadkeymaps).
set -euo pipefail; umask 077
PILE=/srv/media-stack; SRC=$PILE/plan/am6b/kit/bouton-marche/zz-bouton-marche-ignorer.xml; VERROU=$PILE/KODI-VERROU; TS=$(date +%Y%m%d-%H%M%S)
DEST=/storage/.kodi/userdata/keymaps/zz-bouton-marche-ignorer.xml
MODE=${1:-}; [[ $MODE =~ ^--(simuler|appliquer|retour|verifier)$ && $# -eq 1 ]] || { echo "usage : $0 --simuler|--appliquer|--retour|--verifier" >&2; exit 2; }
sec() { grep -m1 "^$1=" "$PILE/secrets/$2" | cut -d= -f2- | tr -d '\r\n'; }
TMP=$(mktemp -d /dev/shm/bm.XXXXXX); chmod 700 "$TMP"; PRIS=0
fin() { local rc=$?; [[ $PRIS == 1 ]] && grep -q '^box-bouton-marche' "$VERROU" 2>/dev/null && rm -f "$VERROU"; rm -rf "$TMP"; exit $rc; }; trap fin EXIT
sec COREELEC_PASSWORD media.env > "$TMP/pw"; printf '#!/bin/sh\ncat %s\n' "$TMP/pw" > "$TMP/ap"; chmod 700 "$TMP/ap"
printf 'user = "%s:%s"\n' "$(sec KODI_WEB_USER apps.env)" "$(sec KODI_WEB_PASSWORD apps.env)" > "$TMP/curl"; H=$(sec COREELEC_HOST media.env)
SO=(-o ConnectTimeout=8 -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=$PILE/config/kodi-ssh/known_hosts -o PubkeyAuthentication=no -o PreferredAuthentications=password,keyboard-interactive -o NumberOfPasswordPrompts=1 -o LogLevel=ERROR)
rssh() { SSH_ASKPASS=$TMP/ap SSH_ASKPASS_REQUIRE=force ssh "${SO[@]}" root@"$H" "$@"; }
rpc() { curl -s -m 10 -K "$TMP/curl" -H 'Content-Type: application/json' -d "$1" "http://$H:8080/jsonrpc" || true; }
die() { echo "ERREUR : $*" >&2; exit 1; }
[[ $(rssh hostname </dev/null) == CoreELEC ]] || die "hôte non CoreELEC"
python3 -I -c 'import sys,xml.etree.ElementTree as E;E.parse(sys.argv[1])' "$SRC" || die "XML du kit invalide"
garde() { local p i
  p=$(rpc '{"jsonrpc":"2.0","id":1,"method":"Player.GetActivePlayers"}'); [[ $p == *'"result":[]'* ]] || die "lecture en cours : rien n'est écrit"
  i=$(rpc '{"jsonrpc":"2.0","id":1,"method":"XBMC.GetInfoBooleans","params":{"booleans":["System.IdleTime(120)"]}}'); [[ $i == *'"System.IdleTime(120)":true'* ]] || die "box active depuis moins de 2 min"
  [[ ! -e $VERROU ]] || die "KODI-VERROU présent"; echo "box-bouton-marche $TS" > "$VERROU"; PRIS=1; }
case $MODE in
--simuler) rssh "ls -l $DEST 2>&1; grep -n -E '<power>|<sleep>' /usr/share/kodi/system/keymaps/keyboard.xml" </dev/null; echo "ferait : copie d'avant, dépôt de $DEST, kodi-send Action(reloadkeymaps)" ;;
--verifier) rssh "ls -l $DEST; cat $DEST | grep -E 'power|sleep'; grep -c 'reloadkeymaps\|Loaded keymap\|zz-bouton' /storage/.kodi/temp/kodi.log; grep -i 'zz-bouton' /storage/.kodi/temp/kodi.log | tail -3" </dev/null ;;
--appliquer) garde
  B=/storage/backup-claude-$TS-bouton-marche
  rssh "mkdir -p $B; cp -p $DEST $B/ 2>/dev/null; true" </dev/null
  SSH_ASKPASS=$TMP/ap SSH_ASKPASS_REQUIRE=force scp -q "${SO[@]}" "$SRC" root@"$H":$DEST
  rssh 'kodi-send --action="Action(reloadkeymaps)" >/dev/null; sleep 2; grep -i -E "zz-bouton|keymap" /storage/.kodi/temp/kodi.log | tail -4' </dev/null
  echo "retour arrière : $0 --retour" ;;
--retour) garde; rssh "rm -f $DEST; kodi-send --action='Action(reloadkeymaps)' >/dev/null; echo retiré" </dev/null ;;
esac
