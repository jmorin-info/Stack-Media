#!/usr/bin/env bash
# kodi-safemode-off.sh --verifier | --appliquer | --retour : désactive le « mode sûr » de CoreELEC (5 plantages en 900 s = .kodi renommé .kodi.FAILED).
# Mécanisme (lu dans /usr/lib/kodi/kodi.sh : NOSAFE_MODE=$HOME/.config/safemode.disable ; activate_safe_mode() sort si le fichier existe) : fichier drapeau vide /storage/.config/safemode.disable.
# Aucune écriture dans /flash ni dans les scripts système. Retour : --retour (supprime le fichier). Pris en compte au prochain lancement de kodi.sh, sans redémarrage.
set -euo pipefail
R=/srv/media-stack/outils/box/kodi-rssh.sh; F=/storage/.config/safemode.disable
case ${1:-} in
 --verifier) $R "grep -n 'NOSAFE_MODE' /usr/lib/kodi/kodi.sh; [ -f $F ] && echo 'drapeau PRESENT' || echo 'drapeau absent'";;
 --appliquer) $R "mkdir -p /storage/backup-claude-safemode && cp -p /usr/lib/kodi/kodi.sh /storage/backup-claude-safemode/kodi.sh.lu 2>/dev/null; : > $F; ls -l $F";;
 --retour) $R "rm -f $F; [ -f $F ] && echo present || echo 'drapeau retiré'";;
 *) echo "usage : $0 --verifier|--appliquer|--retour" >&2; exit 2;;
esac
