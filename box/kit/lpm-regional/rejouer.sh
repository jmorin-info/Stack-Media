#!/usr/bin/env bash
# Correctif « sous-titres régionaux » de Language Preference Manager 1.1.0 (finitions 19/12/2026, CONFIG-APPLIQUEE § 42) : rejoue ou contrôle.
# usage : rejouer.sh --verifier | --appliquer | --retour
#   --verifier  : état sur la box (patché / origine 1.1.0 / version inconnue)
#   --appliquer : pose prefutils.py du kit SEULEMENT si la box a l'original 1.1.0 (md5 270943025eda04864647515fa90b5c73) ; copie datée ; LPM rechargé
#   --retour    : remet l'original 1.1.0 (prefutils.py.origine-1.1.0)
# Garde-fous : CoreELEC vérifié, aucune lecture, KODI-VERROU pris pendant l'écriture. Secrets jamais affichés.
set -euo pipefail
PILE=/srv/media-stack; K=$PILE/plan/am6b/kit/lpm-regional; V=$PILE/KODI-VERROU
F=/storage/.kodi/addons/service.languagepreferencemanager/resources/lib/prefutils.py
ORIG=270943025eda04864647515fa90b5c73; PATCH=def09614c0d81397a90dce67e86b4945
MODE=${1:-}; case $MODE in --verifier|--appliquer|--retour) ;; *) echo "usage : $0 --verifier|--appliquer|--retour" >&2; exit 2;; esac
sec() { grep -m1 "^$1=" "$PILE/secrets/$2" | cut -d= -f2- | tr -d '\r\n'; }
T=$(mktemp -d /dev/shm/lpm.XXXXXX); PRIS=0
fin() { local rc=$?; [[ $PRIS == 1 ]] && rm -f "$V"; rm -rf "$T"; exit $rc; }; trap fin EXIT
sec COREELEC_PASSWORD media.env > $T/pw; chmod 600 $T/pw; printf '#!/bin/sh\ncat %s\n' $T/pw > $T/ap; chmod 700 $T/ap
printf 'user = "%s:%s"\n' "$(sec KODI_WEB_USER apps.env)" "$(sec KODI_WEB_PASSWORD apps.env)" > $T/c; chmod 600 $T/c
H=$(sec COREELEC_HOST media.env)
rssh() { SSH_ASKPASS=$T/ap SSH_ASKPASS_REQUIRE=force ssh -o ConnectTimeout=8 -o UserKnownHostsFile=$PILE/config/kodi-ssh/known_hosts -o PubkeyAuthentication=no -o NumberOfPasswordPrompts=1 -o LogLevel=ERROR root@"$H" "$@"; }
rpc() { curl -s -m 15 -K $T/c -H 'Content-Type: application/json' -d "$1" "http://$H:8080/jsonrpc"; }
[[ $(rssh hostname </dev/null) == CoreELEC ]] || { echo "cible non CoreELEC"; exit 1; }
m=$(rssh "md5sum $F | cut -d' ' -f1" </dev/null)
case $m in $PATCH) etat=patché;; $ORIG) etat="origine 1.1.0";; *) etat="version inconnue ($m)";; esac
echo "LPM prefutils.py : $etat"
[[ $MODE == --verifier ]] && { [[ $etat == patché ]]; exit $?; }
[[ $MODE == --appliquer && $etat == patché ]] && { echo "rien à faire"; exit 0; }
[[ $MODE == --appliquer && $etat != "origine 1.1.0" ]] && { echo "version inattendue : rien posé (relire le correctif sur la nouvelle version)"; exit 1; }
rpc '{"jsonrpc":"2.0","id":1,"method":"Player.GetActivePlayers"}' | grep -q '"result":\[\]' || { echo "lecture en cours : rien fait"; exit 1; }
( set -o noclobber; echo "lpm-rejouer $(date '+%F %T')" > "$V" ) || { echo "KODI-VERROU déjà pris"; exit 1; }; PRIS=1
B=/storage/backup-claude-$(date +%Y%m%d-%H%M%S)-lpm; rssh "mkdir -p $B && cp -p $F $B/" </dev/null
S=$K/prefutils.py; [[ $MODE == --retour ]] && S=$K/prefutils.py.origine-1.1.0
rssh "cat > $F.claude-new && mv $F.claude-new $F && rm -rf $(dirname $F)/__pycache__" < "$S"
rpc '{"jsonrpc":"2.0","id":1,"method":"Addons.SetAddonEnabled","params":{"addonid":"service.languagepreferencemanager","enabled":false}}' >/dev/null; sleep 2
rpc '{"jsonrpc":"2.0","id":1,"method":"Addons.SetAddonEnabled","params":{"addonid":"service.languagepreferencemanager","enabled":true}}' >/dev/null
echo "posé ($MODE), copie : box $B ; md5 $(rssh "md5sum $F | cut -d' ' -f1" </dev/null)"
