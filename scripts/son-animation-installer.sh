#!/bin/bash
# son-animation-20261224 : minuterie media-son-animation (03:20). --simuler (défaut, lecture seule) | --appliquer | --retour
# --retour : arrête et retire la minuterie et le service (la file, l'état et le journal restent ; les remplacements déjà faits se
# défont film par film : python3 -I /srv/media-stack/scripts/qualite/son-animation.py --retour film:ID --appliquer).
set -euo pipefail
MODE=${1:---simuler}
S=/srv/media-stack/scripts
E=/etc/systemd/system
case "$MODE" in
  --simuler)
    echo "installerait : $E/media-son-animation.{service,timer} et $E/media-son-animation.service.d/*.conf, puis activerait la minuterie"
    systemctl list-timers media-son-animation.timer --no-pager || true ;;
  --appliquer)
    install -m 644 $S/media-son-animation.service $S/media-son-animation.timer $E/
    install -d $E/media-son-animation.service.d
    install -m 644 $S/media-son-animation.service.d/*.conf $E/media-son-animation.service.d/
    systemctl daemon-reload
    systemctl enable --now media-son-animation.timer
    systemctl list-timers media-son-animation.timer --no-pager ;;
  --retour)
    systemctl disable --now media-son-animation.timer || true
    rm -f $E/media-son-animation.service $E/media-son-animation.timer
    rm -rf $E/media-son-animation.service.d
    systemctl daemon-reload
    echo "minuterie retirée" ;;
  *) echo "usage : $0 [--simuler|--appliquer|--retour]"; exit 2 ;;
esac
