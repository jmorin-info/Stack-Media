#!/usr/bin/env bash
# kodi-design.sh --simuler | --appliquer | --retour | --capturer NOM : lot design du skin de la box (voir kodi-design.py pour les gardes).
# Retour arrière complet : scripts/kodi-design.sh --retour (patchs DESIGN-FR retirés à l'octet près, ReloadSkin).
set -euo pipefail
exec python3 -I "$(dirname "$0")/kodi-design.py" "$@"
