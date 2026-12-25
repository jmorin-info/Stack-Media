#!/bin/bash
# ia-autour-20261225 (dates) : veille des dates de sortie (05:35 / 17:35), après les dates mondiales.
# --simuler (défaut, lecture seule) | --appliquer | --retour (retire la minuterie et le service ; dates.json est retiré aussi : la page et le
#   calendrier reprennent leur calcul d'avant ; l'historique des dates reste sous config/sorties-monde/)
set -euo pipefail
MODE=${1:---simuler}
S=/srv/media-stack/scripts/sorties
E=/etc/systemd/system
U=media-sorties-dates
B=/var/lib/autre-service/sauvegardes/ia-autour-20261225/dates
case "$MODE" in
  --simuler)
    echo "installerait : $U (service + minuterie + durcissement), copie d'avant sous $B, puis activerait la minuterie (prochain passage : 05:35 ou 17:35)"
    /usr/bin/python3 -I $S/dates-veille.py --simuler ;;
  --appliquer)
    install -d -m 700 "$B/unites-$(date +%Y%m%d-%H%M%S)"
    D=$(ls -d "$B"/unites-* | tail -1)
    for f in $E/$U.service $E/$U.timer; do [ -e "$f" ] && cp -a "$f" "$D/" || echo "absent avant : $f" >> "$D/ABSENTS"; done
    [ -d $E/$U.service.d ] && cp -a $E/$U.service.d "$D/" || echo "absent avant : $E/$U.service.d" >> "$D/ABSENTS"
    install -m 644 $S/$U.service $S/$U.timer $E/
    install -d $E/$U.service.d; install -m 644 $S/$U.service.d/*.conf $E/$U.service.d/
    systemctl daemon-reload
    systemctl enable --now $U.timer
    systemctl list-timers "$U.timer" --no-pager ;;
  --retour)
    systemctl disable --now $U.timer || true
    rm -f $E/$U.service $E/$U.timer; rm -rf $E/$U.service.d
    systemctl daemon-reload
    /usr/bin/python3 -I $S/dates-veille.py --retour
    echo "retiré" ;;
  *) echo "usage : $0 [--simuler|--appliquer|--retour]"; exit 2 ;;
esac
