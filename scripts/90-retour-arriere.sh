#!/usr/bin/env bash
# Retour arrière COMPLET de la pile média « media » (rien d'autre sur la machine n'en dépend).
# --simuler  : affiche les actions
# --appliquer: arrête et supprime les conteneurs + le réseau media-net, démonte le FUSE AllDebrid orphelin,
#              DÉPLACE config/ vers sauvegardes/<date>-config-retour (pas de suppression définitive)
# --retour   : annule le retour arrière (restaure la dernière config déplacée et relance la pile)
# Bibliothèque (/srv/media/library) et secrets : jamais touchés. Suppression définitive (manuelle, documentée) :
#   rm -rf /srv/media-stack/sauvegardes/<date>-config-retour  /srv/media/library/.cache-debrid  /srv/media/library/.decypharr-symlinks
set -euo pipefail
PILE=/srv/media-stack; MNT=/srv/media/debrid/alldebrid
MODE=${1:-}; case "$MODE" in --simuler|--appliquer|--retour) ;; *) echo "usage : $0 --simuler|--appliquer|--retour" >&2; exit 2;; esac
run() { if [[ $MODE == --simuler ]]; then echo "[simulation] $*"; else "$@"; fi; }
cd "$PILE"
if [[ $MODE == --retour ]]; then
  last=$(ls -1d sauvegardes/*-config-retour 2>/dev/null | tail -1); [[ -n $last ]] || { echo "aucune config à restaurer" >&2; exit 1; }
  [[ -e config ]] && { echo "config/ existe déjà : abandon" >&2; exit 1; }
  run mv "$last" config
  run docker compose -p media config --quiet
  run docker compose -p media up -d
  exit 0
fi
run docker compose -p media down --remove-orphans
if findmnt -n "$MNT" >/dev/null 2>&1; then run umount -l "$MNT"; fi
TS=$(date +%Y%m%d-%H%M%S)
run mkdir -p sauvegardes
run mv config "sauvegardes/$TS-config-retour"
echo "Retour arrière $MODE terminé. Vérifier : docker ps -a --filter label=com.docker.compose.project=media ; docker network ls | grep media-net"
