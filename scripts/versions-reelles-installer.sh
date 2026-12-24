#!/bin/bash
# versions-reelles-20261224 : minuterie media-versions-reelles (13:20 et 15:20). --simuler (défaut, lecture seule) | --appliquer | --retour
# --retour : arrête et retire la minuterie et le service (les relevés restent sur disque ; lecture seule, rien à défaire).
set -euo pipefail
MODE=${1:---simuler}
S=/srv/media-stack/scripts
E=/etc/systemd/system
case "$MODE" in
  --simuler)
    echo "installerait : $E/media-versions-reelles.{service,timer} et $E/media-versions-reelles.service.d/*.conf, puis activerait la minuterie"
    systemctl list-timers media-versions-reelles.timer --no-pager || true ;;
  --appliquer)
    install -m 644 $S/media-versions-reelles.service $S/media-versions-reelles.timer $E/
    install -d $E/media-versions-reelles.service.d
    install -m 644 $S/media-versions-reelles.service.d/*.conf $E/media-versions-reelles.service.d/
    systemctl daemon-reload
    systemctl enable --now media-versions-reelles.timer
    systemctl list-timers media-versions-reelles.timer --no-pager ;;
  --retour)
    systemctl disable --now media-versions-reelles.timer || true
    rm -f $E/media-versions-reelles.service $E/media-versions-reelles.timer
    rm -rf $E/media-versions-reelles.service.d
    systemctl daemon-reload
    echo "minuterie retirée" ;;
  *) echo "usage : $0 [--simuler|--appliquer|--retour]"; exit 2 ;;
esac
