#!/bin/bash
# tv-lg-installer.sh : pose les unités de l'alimentation de la TV LG par le réseau (tv-lg-20261222).
#   --simuler   dit ce qui serait fait, ne change rien
#   --appliquer copie media-tv-lg.{path,service} et media-tv-veille.{timer,service} dans /etc/systemd/system, crée le dépôt partagé
#               avec la page (config/demandes/data/tv-lg, propriétaire media), active le dépôt et le filet de sécurité
#   --retour    arrête et retire les quatre unités et l'éventuelle extinction programmée ; garde les données (etat.json, reglages.json)
# Rien n'est fait sur la TV ni sur la box. Copie datée des unités existantes : /var/lib/autre-service/sauvegardes/tv-lg-20261222/
set -euo pipefail
P=/srv/media-stack
S=$P/scripts
D=$P/config/demandes/data/tv-lg
B=/var/lib/autre-service/sauvegardes/tv-lg-20261222
UNITES=(media-tv-lg.path media-tv-lg.service media-tv-veille.timer media-tv-veille.service)
MODE=${1:-}
case $MODE in --simuler|--appliquer|--retour) ;; *) echo "usage : $0 --simuler | --appliquer | --retour" >&2; exit 2 ;; esac
faire() { if [[ $MODE == --simuler ]]; then echo "  (simulation) $*"; else "$@"; fi; }

if [[ $MODE == --retour ]]; then
  systemctl disable --now media-tv-lg.path media-tv-veille.timer 2>/dev/null || true
  systemctl stop media-tv-lg-programme.timer media-tv-lg-programme.service 2>/dev/null || true
  for u in "${UNITES[@]}"; do rm -f /etc/systemd/system/$u; done
  rm -f /var/lib/media-tv-lg/eteinte-volontaire.json /var/lib/media-tv-lg/programme.json
  systemctl daemon-reload
  echo "retour fait : unités retirées (données gardées dans $D)"
  exit 0
fi

for u in "${UNITES[@]}"; do
  [[ -f $S/$u ]] || { echo "manque $S/$u" >&2; exit 1; }
  if [[ -f /etc/systemd/system/$u ]] && ! cmp -s $S/$u /etc/systemd/system/$u; then
    faire mkdir -p $B; faire cp -p /etc/systemd/system/$u $B/$u.avant-$(date +%Y%m%d-%H%M%S)
  fi
  faire install -m 0644 $S/$u /etc/systemd/system/$u
done
faire install -d -o 985 -g 966 -m 0770 $D $D/demandes
faire install -d -m 0755 /var/lib/media-tv-lg
faire systemctl daemon-reload
for u in media-tv-lg.service media-tv-veille.service; do
  if [[ $MODE == --appliquer ]]; then systemd-analyze verify /etc/systemd/system/$u 2>&1 | grep -v -E 'media-notifier-echec|^$' || true; fi
done
faire systemctl enable --now media-tv-lg.path media-tv-veille.timer
faire systemctl start media-tv-lg.service
echo "fait. État : systemctl list-timers media-tv-veille.timer ; journalctl -u media-tv-lg -u media-tv-veille -n 20"
