#!/usr/bin/env bash
# box-telemetrie-installer.sh : installe la minuterie de télémétrie mémoire de la box (22/12/2026). LECTURE SEULE sur la box (un SSH toutes les 15 min).
# usage : box-telemetrie-installer.sh --simuler | --appliquer | --retour    (--retour : retire minuterie et service ; /var/lib/media-box-telemetrie est gardé)
set -euo pipefail
PILE=/srv/media-stack; SAUV=$PILE/sauvegardes/box-telemetrie-20261222; U=media-box-telemetrie; S=$PILE/scripts
case ${1:-} in
  --simuler) python3 -I "$S/box-telemetrie.py" --essai; python3 -I "$S/box-telemetrie.py" --simuler
    for f in $U.service $U.timer $U.service.d/durcissement-20261222.conf; do [[ -e /etc/systemd/system/$f ]] && echo "$f : installé" || echo "$f : serait installé"; done ;;
  --appliquer)
    python3 -I "$S/box-telemetrie.py" --essai >/dev/null
    for t in service timer; do systemd-analyze verify "$S/$U.$t" 2>&1 | grep -v -i 'notifier-echec' || true; done
    mkdir -p "$SAUV"; ts=$(date +%Y%m%d-%H%M%S)
    for f in $U.service $U.timer $U.service.d/durcissement-20261222.conf; do [[ -e /etc/systemd/system/$f ]] && cp -a "/etc/systemd/system/$f" "$SAUV/$(basename $f).avant-$ts" || true; done
    install -m 644 "$S/$U.service" "$S/$U.timer" /etc/systemd/system/
    install -d -m 755 /etc/systemd/system/$U.service.d; install -m 644 "$S/$U.service.d/durcissement-20261222.conf" /etc/systemd/system/$U.service.d/
    systemctl daemon-reload; systemctl enable --now $U.timer; systemctl list-timers $U.timer --no-pager; echo "retour : $0 --retour" ;;
  --retour)
    systemctl disable --now $U.timer 2>/dev/null || true; systemctl stop $U.service 2>/dev/null || true
    rm -rf /etc/systemd/system/$U.service /etc/systemd/system/$U.timer /etc/systemd/system/$U.service.d; systemctl daemon-reload; echo "retiré ; données gardées" ;;
  *) echo "usage : $0 --simuler | --appliquer | --retour" >&2; exit 2 ;;
esac
