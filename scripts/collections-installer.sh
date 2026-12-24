#!/usr/bin/env bash
# collections-installer.sh : installe les minuteries du chantier collections-20261219 (demande de jmorin du 19/12/2026).
#   media-journal-visionnage.timer  chaque minute : journal de visionnage (1 lecture JSON-RPC au plus, rien si la box est éteinte)
#   media-collections.timer         toutes les heures (:23) : collections intelligentes (page 8480, /api/collections)
#   media-integrite.timer           chaque nuit à 01:15 : contrôle d'intégrité (faible priorité, CPU seulement, pause pendant une lecture)
# Chaque service a OnFailure=media-notifier-echec@%n.service (alerte ntfy, anti-répétition 6 h), comme les autres unités media-*.
# usage : collections-installer.sh --simuler | --appliquer | --retour
# --retour : arrête et retire les 3 minuteries et services (données gardées ; voir --retour de chaque script pour les mettre de côté).
set -euo pipefail
PILE=/srv/media-stack
SAUV=$PILE/sauvegardes/collections-20261219
UNITES=(media-journal-visionnage media-collections media-integrite)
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
    echo "minuteries retirées ; données gardées (config/demandes/data/{visionnage,collections,integrite}, config/integrite)" ;;
  *) echo "usage : $0 --simuler | --appliquer | --retour" >&2; exit 2 ;;
esac
