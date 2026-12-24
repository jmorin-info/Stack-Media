#!/bin/bash
# audit-expert-integration-20261224 : versions « à choisir » (minuterie 04:05 prises / 16:20 liste + décisions lues dès leur dépôt).
# --simuler (défaut, lecture seule) | --appliquer | --retour (retire minuterie, chemin et services ; listes et décisions restent)
set -euo pipefail
MODE=${1:---simuler}
S=/srv/media-stack/scripts
E=/etc/systemd/system
U="media-qualite-a-choisir.service media-qualite-a-choisir.timer media-qualite-a-choisir-decisions.service media-qualite-a-choisir-decisions.path"
case "$MODE" in
  --simuler)
    echo "installerait : $U (+ durcissement), puis activerait la minuterie et le chemin" ;;
  --appliquer)
    install -d -o media -g media /srv/media-stack/config/demandes/data/qualite/decisions
    for u in $U; do install -m 644 $S/$u $E/; done
    for d in media-qualite-a-choisir media-qualite-a-choisir-decisions; do install -d $E/$d.service.d; install -m 644 $S/$d.service.d/*.conf $E/$d.service.d/; done
    systemctl daemon-reload
    systemctl enable --now media-qualite-a-choisir.timer media-qualite-a-choisir-decisions.path
    systemctl list-timers media-qualite-a-choisir.timer --no-pager ;;
  --retour)
    systemctl disable --now media-qualite-a-choisir.timer media-qualite-a-choisir-decisions.path || true
    for u in $U; do rm -f $E/$u; done
    rm -rf $E/media-qualite-a-choisir.service.d $E/media-qualite-a-choisir-decisions.service.d
    systemctl daemon-reload
    echo "retiré" ;;
  *) echo "usage : $0 [--simuler|--appliquer|--retour]"; exit 2 ;;
esac
