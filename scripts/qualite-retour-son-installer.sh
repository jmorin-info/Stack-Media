#!/bin/bash
# audit-expert-integration-20261224 : minuterie media-qualite-retour-son (11:05, 17:05). --simuler (défaut) | --appliquer | --retour
#
#
set -euo pipefail
MODE=${1:---simuler}
S=/srv/media-stack/scripts
E=/etc/systemd/system
case "$MODE" in
  --simuler)
    echo "installerait : $E/media-qualite-retour-son.{service,timer} et $E/media-qualite-retour-son.service.d/*.conf, puis activerait la minuterie"
    systemctl list-timers media-qualite-retour-son.timer --no-pager || true ;;
  --appliquer)
    install -m 644 $S/media-qualite-retour-son.service $S/media-qualite-retour-son.timer $E/
    install -d $E/media-qualite-retour-son.service.d
    install -m 644 $S/media-qualite-retour-son.service.d/*.conf $E/media-qualite-retour-son.service.d/
    systemctl daemon-reload
    systemctl enable --now media-qualite-retour-son.timer
    systemctl list-timers media-qualite-retour-son.timer --no-pager ;;
  --retour)
    systemctl disable --now media-qualite-retour-son.timer || true
    rm -f $E/media-qualite-retour-son.service $E/media-qualite-retour-son.timer
    rm -rf $E/media-qualite-retour-son.service.d
    systemctl daemon-reload
    echo "minuterie retirée" ;;
  *) echo "usage : $0 [--simuler|--appliquer|--retour]"; exit 2 ;;
esac
