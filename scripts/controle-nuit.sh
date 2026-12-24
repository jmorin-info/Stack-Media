#!/usr/bin/env bash
# Contrôle de bout en bout de la pile média, chaque nuit (registre-20261219). Lecture seule : voir scripts/controle-nuit.py.
# usage : controle-nuit.sh --simuler      contrôles affichés, rien écrit, aucune notification
#         controle-nuit.sh --appliquer    + état /var/lib/media-controle/dernier.json, 1 message ntfy si anomalie, tuile Homepage
#         controle-nuit.sh --installer    installe et active media-controle-nuit.timer (06:25 chaque jour)
#         controle-nuit.sh --retour       arrête la minuterie, retire les unités et l'état (la tuile Homepage disparaît au passage suivant)
set -euo pipefail
S=/srv/media-stack/scripts
case "${1:-}" in
  --simuler|--appliquer) exec /usr/bin/python3 -I "$S/controle-nuit.py" "$1" ;;
  --installer)
    install -m 644 "$S/media-controle-nuit.service" "$S/media-controle-nuit.timer" /etc/systemd/system/
    systemctl daemon-reload; systemctl enable --now media-controle-nuit.timer
    systemctl list-timers media-controle-nuit.timer --no-pager ;;
  --retour)
    systemctl disable --now media-controle-nuit.timer 2>/dev/null || true
    rm -f /etc/systemd/system/media-controle-nuit.service /etc/systemd/system/media-controle-nuit.timer
    systemctl daemon-reload
    rm -f /var/lib/media-controle/dernier.json
    /usr/bin/python3 -I "$S/homepage-etat.py" --appliquer || true
    echo "retiré" ;;
  *) echo "usage : $0 --simuler | --appliquer | --installer | --retour" >&2; exit 2 ;;
esac
