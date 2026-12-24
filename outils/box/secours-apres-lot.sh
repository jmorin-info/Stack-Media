#!/bin/bash
# Déploie le mode secours sur la box après le lot du soir : attend que media-lot-soir-20261220 soit terminé, puis essaie secours-box.sh --appliquer toutes les 2 min (il refuse tout seul si la box n'est pas au repos) jusqu'au lendemain 03:00.
set -u
cd /srv/media-stack
FIN=$(date -d 'tomorrow 03:00' +%s)
while systemctl is-active --quiet media-lot-soir-20261220b; do [ $(date +%s) -ge $FIN ] && { echo "$(date +%T) lot toujours actif : abandon"; exit 3; }; sleep 60; done
echo "$(date +%T) lot terminé"
while [ $(date +%s) -lt $FIN ]; do
  if scripts/secours-box.sh --appliquer; then echo "$(date +%T) mode secours déployé"; exit 0; fi
  sleep 120
done
echo "$(date +%T) box jamais au repos : abandon, rien écrit"; exit 3
