#!/usr/bin/env bash
# reperes-installer.sh : installe les minuteries du chantier reperes-20261219 (demande de jmorin du 19/12/2026).
#   media-reperes.timer           chaque nuit à 00:40 (jusqu'à 07:15 au plus) : passe de rattrapage, CPU seulement, très basse priorité
#   media-reperes-nouveaux.timer  toutes les 15 min : épisodes/films importés depuis le dernier passage (40 lectures au plus, pause pendant une lecture)
# Chaque service a OnFailure=media-notifier-echec@%n.service (alerte ntfy, anti-répétition 6 h), comme les autres unités media-*.
# usage : reperes-installer.sh --simuler | --appliquer | --retour
# --retour : retire les 2 minuteries et services (base de repères gardée ; « reperes-calcul.py --retour » la met de côté et retire l'instantané).
set -euo pipefail
PILE=/srv/media-stack
SAUV=$PILE/sauvegardes/reperes-20261219
UNITES=(media-reperes media-reperes-nouveaux)
mode=${1:-}

case $mode in
  --simuler)
    for u in "${UNITES[@]}"; do
      for t in service timer; do
        f=/etc/systemd/system/$u.$t
        if [[ -e $f ]] && cmp -s "$PILE/scripts/$u.$t" "$f"; then echo "$u.$t : déjà installé, identique"
        elif [[ -e $f ]]; then echo "$u.$t : installé mais différent (serait remplacé, copie d'avant gardée)"
        else echo "$u.$t : serait installé"; fi
      done
      echo "  état : $(systemctl is-enabled "$u.timer" 2>/dev/null || true) / $(systemctl is-active "$u.timer" 2>/dev/null || true)"
    done ;;
  --appliquer)
    for u in "${UNITES[@]}"; do
      for t in service timer; do systemd-analyze verify "$PILE/scripts/$u.$t" 2>&1 | grep -v -i 'notifier-echec' || true; done
    done
    mkdir -p "$SAUV"
    ts=$(date +%Y%m%d-%H%M%S)
    for u in "${UNITES[@]}"; do
      for t in service timer; do
        f=/etc/systemd/system/$u.$t
        [[ -e $f ]] && cp -a "$f" "$SAUV/$u.$t.avant-$ts"
        install -m 644 "$PILE/scripts/$u.$t" "$f"
      done
    done
    systemctl daemon-reload
    for u in "${UNITES[@]}"; do systemctl enable --now "$u.timer"; done
    systemctl list-timers "${UNITES[@]/%/.timer}" --no-pager
    echo "retour : $0 --retour" ;;
  --retour)
    for u in "${UNITES[@]}"; do
      systemctl disable --now "$u.timer" 2>/dev/null || true
      systemctl stop "$u.service" 2>/dev/null || true
      rm -f "/etc/systemd/system/$u.service" "/etc/systemd/system/$u.timer"
    done
    systemctl daemon-reload
    echo "minuteries retirées ; base gardée (config/reperes/reperes.db). Pour la mettre de côté : reperes-calcul.py --retour" ;;
  *) echo "usage : $0 --simuler | --appliquer | --retour" >&2; exit 2 ;;
esac
