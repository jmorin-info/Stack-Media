#!/usr/bin/env bash
# Applique une LISTE VALIDEE de doublons du disque Trident (plan/trident/A-VALIDER-DOUBLONS.md).
# Aucune suppression : déplacement vers /srv/media/trident/.corbeille-doublons/<horodatage>/ (même disque, renommage),
# puis rescan Radarr/Sonarr si un fichier géré est concerné. Purge définitive : manuelle ultérieurement.
#
#   doublons-appliquer.sh --simuler  --liste FICHIER [--prive]   (défaut : n'écrit rien)
#   doublons-appliquer.sh --appliquer --liste FICHIER [--prive]
#   doublons-appliquer.sh --retour HORODATAGE                     (remet les fichiers à leur place)
#   doublons-appliquer.sh --prive --simuler                       (dossiers privés seuls : agrégats, aucun nom)
# FICHIER : « supprimer E1-E40 sauf E12 ; T1-T60 sauf T7 ; T9=b ; P1 » (E = exacts, T = titre, Tn=b : garder la version b,
#   P1 = dossiers privés : appliqué seulement si --prive est aussi donné).
set -euo pipefail
cd /srv/media-stack/scripts/trident
mode="--simuler"; args=()
while [ $# -gt 0 ]; do
  case "$1" in
    --simuler|--appliquer) mode="$1"; shift ;;
    --retour|--liste) args+=("$1" "${2:?valeur manquante pour $1}"); shift 2 ;;
    --prive) args+=("$1"); shift ;;
    -h|--help) sed -n 2,12p "$0"; exit 0 ;;
    *) echo "Argument inconnu : $1" >&2; exit 2 ;;
  esac
done
if [ "$mode" = "--appliquer" ] && pgrep -f 'importer-films.py|sonarr-renommer' >/dev/null; then
  echo "Un import/renommage Trident est en cours : abandon." >&2; exit 3
fi
[ -d /srv/media/trident/Films ] || { echo "Disque Trident non monté." >&2; exit 4; }
if printf '%s\n' "${args[@]}" | grep -qx -- '--retour'; then set -- "${args[@]}"
elif [ "$mode" = "--appliquer" ]; then set -- --appliquer "${args[@]}"; else set -- --simuler "${args[@]}"; fi
exec ionice -c3 nice -n19 python3 -I /srv/media-stack/scripts/trident/doublons-appliquer.py "$@"
