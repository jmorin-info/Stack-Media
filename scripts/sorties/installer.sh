#!/bin/bash
# sorties-monde-20261224 : dates mondiales (05:20 / 17:20) et veille des nouveautés (toutes les 30 min).
# --simuler (défaut, lecture seule) | --appliquer | --retour (retire minuteries et services ; monde.json et nouveautes.json restent)
set -euo pipefail
MODE=${1:---simuler}
S=/srv/media-stack/scripts/sorties
E=/etc/systemd/system
U="media-sorties-monde media-veille-nouveautes"
case "$MODE" in
  --simuler)
    echo "installerait : $U (service + minuterie + durcissement), puis activerait les deux minuteries" ;;
  --appliquer)
    install -d -o media -g media /srv/media-stack/config/demandes/data/sorties
    install -d /srv/media-stack/config/sorties-monde
    for u in $U; do
      install -m 644 $S/$u.service $S/$u.timer $E/
      install -d $E/$u.service.d; install -m 644 $S/$u.service.d/*.conf $E/$u.service.d/
    done
    systemctl daemon-reload
    systemctl enable --now media-sorties-monde.timer media-veille-nouveautes.timer
    systemctl list-timers 'media-sorties-monde.timer' 'media-veille-nouveautes.timer' --no-pager ;;
  --retour)
    systemctl disable --now media-sorties-monde.timer media-veille-nouveautes.timer || true
    for u in $U; do rm -f $E/$u.service $E/$u.timer; rm -rf $E/$u.service.d; done
    systemctl daemon-reload
    echo "retiré" ;;
  *) echo "usage : $0 [--simuler|--appliquer|--retour]"; exit 2 ;;
esac
