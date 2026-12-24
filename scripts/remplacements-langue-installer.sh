#!/bin/bash
# Installation de la minuterie de nuit des remplacements de langue (chantier remplacements-langue-20261222).
# usage : remplacements-langue-installer.sh --simuler | --appliquer | --retour
#   --simuler  : montre ce qui serait copié et activé (rien n'est écrit)
#   --appliquer: copie l'unité, la minuterie et le durcissement dans /etc/systemd/system (copie datée de l'existant d'abord), active la minuterie
#   --retour   : arrête et retire la minuterie (les remplacements déjà faits restent ; retour d'un titre ou d'une nuit :
#                python3 -I scripts/qualite/remplacements-langue.py --retour film:ID|serie:ID:S|nuit:AAAAMMJJ --appliquer)
set -euo pipefail
MODE=${1:-}
S=/srv/media-stack/scripts
E=/etc/systemd/system
B=/var/lib/autre-service/sauvegardes/remplacements-langue-20261222/unites-$(date +%Y%m%d-%H%M%S)
U=media-remplacements-langue
case "$MODE" in
  --simuler)
    echo "copierait : $S/$U.service $S/$U.timer $S/$U.service.d/durcissement-20261222.conf -> $E/"
    for f in "$U.service" "$U.timer" "$U.service.d/durcissement-20261222.conf"; do
      if [[ -e $E/$f ]]; then cmp -s "$S/$f" "$E/$f" && echo "  $f : identique" || echo "  $f : différent (copie datée avant remplacement)"; else echo "  $f : nouveau"; fi
    done
    systemd-analyze verify "$S/$U.service" "$S/$U.timer" 2>&1 | grep -v -E 'media-notifier-echec|^$' || true
    echo "activerait : systemctl enable --now $U.timer"
    ;;
  --appliquer)
    mkdir -p "$B"
    for f in "$U.service" "$U.timer"; do [[ -e $E/$f ]] && cp -p "$E/$f" "$B/" || true; done
    [[ -d $E/$U.service.d ]] && cp -rp "$E/$U.service.d" "$B/" || true
    install -m 0644 "$S/$U.service" "$S/$U.timer" "$E/"
    install -d -m 0755 "$E/$U.service.d"
    install -m 0644 "$S/$U.service.d/durcissement-20261222.conf" "$E/$U.service.d/"
    systemctl daemon-reload
    systemctl enable --now "$U.timer"
    systemctl list-timers "$U.timer" --no-pager
    echo "copie de l'existant (s'il y en avait) : $B"
    ;;
  --retour)
    systemctl disable --now "$U.timer" 2>/dev/null || true
    mkdir -p "$B"
    for f in "$U.service" "$U.timer"; do [[ -e $E/$f ]] && mv "$E/$f" "$B/" || true; done
    [[ -d $E/$U.service.d ]] && mv "$E/$U.service.d" "$B/" || true
    systemctl daemon-reload
    echo "minuterie retirée (unités rangées dans $B) ; remplacements déjà faits conservés"
    ;;
  *) echo "usage : $0 --simuler | --appliquer | --retour" >&2; exit 2 ;;
esac
