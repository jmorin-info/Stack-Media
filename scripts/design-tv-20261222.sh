#!/usr/bin/env bash
# design-tv-20261222.sh : phase 2 du design TV « Kodi à l'image de la PWA » (plan/design-tv-20261222/DIRECTION.md), lots réversibles séparément.
#   --simuler [LOT ...]       rien n'est écrit sur la box : patchs joués deux fois puis retirés sur une copie du skin lue en lecture seule,
#                             JSON du kit comparés à la box, réglages qui changeraient. Code 0 = prêt.
#   --verifier                lecture seule : état de chaque lot.
#   --appliquer LOT           pose UN lot ; REFUSÉ si la TV est éteinte (hpd_state = 0 : résultat invisible).
#   --retour LOT|tout         retire un lot (ou tous, dans l'ordre inverse) ; possible TV éteinte.
#   --mesurer ETIQUETTE       lecture seule : temps de chargement de chaque rangée de l'accueil (reel/mesures-accueil.json).
#   --appliquer --sans-ecran [LOT ...]  pose sans image (décision de jmorin du 22/12 : TV débranchée) : contrôles sans écran, retour automatique par lot.
#   --captures-apres          toutes les captures « après » (TV allumée) dans plan/design-tv-20261222/reel/.
#   --capturer NOM ECRAN      navigation gardée puis capture dans plan/design-tv-20261222/reel/NOM.png, retour à l'accueil (TV allumée).
# LOTS (ordre conseillé) : reglages accueil barre libelles osdalign pastilles fiche
# Gardes, copies, verrou, rechargement au repos, contrôle et retour automatique : voir l'en-tête de scripts/design-tv-20261222.py.
set -euo pipefail
umask 022
ICI=$(cd "$(dirname "$0")" && pwd)
case ${1:-} in
  --simuler|--verifier|--appliquer|--retour|--mesurer|--capturer|--captures-apres) ;;
  *) echo "usage : $0 --simuler [LOT ...] | --verifier | --appliquer LOT | --retour LOT|tout | --mesurer ETIQUETTE | --capturer NOM ECRAN" >&2; exit 2 ;;
esac
exec python3 -I "$ICI/design-tv-20261222.py" "$@"
