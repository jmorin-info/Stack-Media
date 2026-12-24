#!/usr/bin/env bash
# kodi-activer-connexions.sh : active les connexions « Kodi » de Radarr et Sonarr puis lance le premier scan.
# Prérequis : kodi-appliquer.sh --appliquer réussi (serveur web Kodi actif, identifiants KODI_WEB_*).
# Modes :
#   --simuler    lit Radarr/Sonarr (GET) et teste Kodi (JSONRPC.Ping) ; n'écrit rien
#   --appliquer  sauvegarde les connexions (sauvegardes/<date>-kodi-connexions/, 600), active les déclencheurs
#                (import, mise à niveau, renommage, suppressions), mise à jour de la bibliothèque (« Clean Library » DÉCOCHÉ : le nettoyage est ciblé, kodi-nettoyage-cible.py),
#                teste chaque connexion (bouton « Test » par API) AVANT d'enregistrer, puis VideoLibrary.Scan
#   --retour     remet les connexions telles qu'avant (dernière sauvegarde) : inactives
# Secrets lus dans /srv/media-stack/secrets, jamais affichés.
set -euo pipefail
umask 077
PILE=/srv/media-stack
OUTILS=$PILE/scripts/kodi-outils.py
export KIT_SECRETS=${KIT_SECRETS:-$PILE/secrets}
export KIT_SAUVEGARDES=${KIT_SAUVEGARDES:-$PILE/sauvegardes}
MODE=${1:-}
case $MODE in --simuler|--appliquer|--retour) ;; *) echo "usage : $0 --simuler|--appliquer|--retour" >&2; exit 2 ;; esac
[[ $# -eq 1 ]] || { echo "usage : $0 --simuler|--appliquer|--retour" >&2; exit 2; }
py() { python3 -I "$OUTILS" "$@"; }
HOTE=${KIT_KODI_HOTE:-$(grep -m1 '^COREELEC_HOST=' "$KIT_SECRETS/media.env" | cut -d= -f2-)}
HTTP=$HOTE:${KIT_KODI_PORT:-8080}

echo "== Kodi ($HTTP)"
if py kodi ping-http --http "$HTTP"; then
  echo "  JSONRPC.Ping authentifié : pong"
else
  echo "  Kodi injoignable ou serveur web inactif / identifiants refusés"
  [[ $MODE == --appliquer ]] && { echo "ERREUR : lancer d'abord kodi-appliquer.sh --appliquer (rien n'a été modifié)" >&2; exit 1; }
fi

echo "== Radarr / Sonarr"
py connexions "$MODE"

if [[ $MODE == --retour ]]; then
  echo "== Retour terminé : connexions Kodi remises dans leur état précédent"
  exit 0
fi
echo "== Premier scan de la bibliothèque"
if [[ $MODE == --simuler ]]; then
  py kodi scan --http "$HTTP" --simuler
else
  py kodi scan --http "$HTTP"
  echo "  suivi : la bibliothèque se remplit sur la box (quelques minutes selon le nombre de titres)."
  echo "  contrôle : Vidéos > Films / Séries ; ou importer un film dans Radarr et vérifier « Récemment ajoutés »."
fi
