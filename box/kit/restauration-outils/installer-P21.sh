#!/usr/bin/env bash
# installer-P21.sh : installe le test de restauration de la sauvegarde de la box (script + unité + minuterie).
#   --simuler   affiche ce qui serait fait, vérifie les unités (systemd-analyze verify sur les copies locales), n'écrit rien
#   --appliquer copie datée de l'existant, copie dans scripts/ et /etc/systemd/system, daemon-reload, active la minuterie
#   --retour    désactive la minuterie, retire les unités et le script (copie gardée dans le dossier de sauvegarde)
set -euo pipefail
ICI=$(cd "$(dirname "$0")" && pwd)
PILE=/srv/media-stack; SD=/etc/systemd/system
SAUV=/var/lib/autre-service/sauvegardes/media-p21-restauration-$(date +%Y%m%d-%H%M%S)
F_SCRIPT=box-restauration-test.py; UNITES=(media-box-restauration.service media-box-restauration.timer)
MODE=${1:-}
case $MODE in --simuler|--appliquer|--retour) ;; *) echo "mode attendu : --simuler | --appliquer | --retour" >&2; exit 2 ;; esac
[[ $EUID -eq 0 ]] || { echo "à lancer en root" >&2; exit 1; }
python3 -m py_compile "$ICI/$F_SCRIPT"
case $MODE in
--simuler)
  echo "copierait $ICI/$F_SCRIPT -> $PILE/scripts/ (755) ; ${UNITES[*]} -> $PILE/scripts/ et $SD/ ; sauvegarde « avant » : $SAUV"
  T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
  for u in "${UNITES[@]}"; do sed "s#/srv/media-stack/scripts/$F_SCRIPT#$ICI/$F_SCRIPT#" "$ICI/$u" > "$T/$u"; done
  cp "$SD/media-notifier-echec@.service" "$T/" 2>/dev/null || true
  systemd-analyze verify "$T/media-box-restauration.service" "$T/media-box-restauration.timer" && echo "unités : syntaxe valide"
  ;;
--appliquer)
  mkdir -p "$SAUV"
  for f in "$PILE/scripts/$F_SCRIPT" "${UNITES[@]/#/$PILE/scripts/}" "${UNITES[@]/#/$SD/}"; do [[ -e $f ]] && cp -p "$f" "$SAUV/" || true; done
  install -m 755 "$ICI/$F_SCRIPT" "$PILE/scripts/$F_SCRIPT"
  for u in "${UNITES[@]}"; do install -m 644 "$ICI/$u" "$PILE/scripts/$u"; install -m 644 "$ICI/$u" "$SD/$u"; done
  systemctl daemon-reload; systemctl enable --now media-box-restauration.timer
  systemctl list-timers media-box-restauration.timer --no-pager
  echo "installé ; avant : $SAUV ; retour : $0 --retour"
  ;;
--retour)
  mkdir -p "$SAUV"
  systemctl disable --now media-box-restauration.timer 2>/dev/null || true
  for f in "${UNITES[@]/#/$SD/}" "${UNITES[@]/#/$PILE/scripts/}" "$PILE/scripts/$F_SCRIPT"; do [[ -e $f ]] && mv -f "$f" "$SAUV/"; done
  systemctl daemon-reload; systemctl reset-failed media-box-restauration.service 2>/dev/null || true
  echo "retiré ; fichiers gardés dans $SAUV (l'état /var/lib/media-bilan/box-restauration.etat est laissé)"
  ;;
esac
