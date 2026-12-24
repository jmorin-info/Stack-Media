#!/usr/bin/env bash
# ecran-noir-installer.sh : installe la minuterie du chien de garde « écran noir » de la box (demande de jmorin du 20/12/2026, incident de 20:20).
#   media-ecran-noir.timer : toutes les minutes (5 min après le démarrage de la station) ; media-ecran-noir.service : OnFailure=media-notifier-echec@ comme les autres unités media-*.
#   Logique et gardes : scripts/kodi-ecran-noir.py (hors lecture, hors économiseur, Accueil, 2 clichés noirs à 30 s, réaffichage, ReloadSkin puis redémarrage, 1 par 30 min).
# usage : ecran-noir-installer.sh --simuler | --appliquer | --retour
# --retour : retire la minuterie et le service ; l'état /var/lib/media-ecran-noir/ est gardé.
set -euo pipefail
PILE=/srv/media-stack; SAUV=$PILE/sauvegardes/ecran-noir-20261220; U=media-ecran-noir
mode=${1:-}
case $mode in
  --simuler)
    python3 -I "$PILE/scripts/kodi-ecran-noir.py" --essai | grep -c '^ok' | sed 's/^/essais de logique réussis : /'
    for t in service timer; do f=/etc/systemd/system/$U.$t
      if [[ -e $f ]] && cmp -s "$PILE/scripts/$U.$t" "$f"; then echo "$U.$t : déjà installé, identique"
      elif [[ -e $f ]]; then echo "$U.$t : installé mais différent (serait remplacé, copie d'avant gardée)"
      else echo "$U.$t : serait installé"; fi; done
    echo "état : $(systemctl is-enabled $U.timer 2>/dev/null || true) / $(systemctl is-active $U.timer 2>/dev/null || true)"
    echo "== un cycle à blanc (aucune action) :"; python3 -I "$PILE/scripts/kodi-ecran-noir.py" --simuler ;;
  --appliquer)
    python3 -I "$PILE/scripts/kodi-ecran-noir.py" --essai >/dev/null
    for t in service timer; do systemd-analyze verify "$PILE/scripts/$U.$t" 2>&1 | grep -v -i 'notifier-echec' || true; done
    mkdir -p "$SAUV"; ts=$(date +%Y%m%d-%H%M%S)
    for t in service timer; do f=/etc/systemd/system/$U.$t; [[ -e $f ]] && cp -a "$f" "$SAUV/$U.$t.avant-$ts"; install -m 644 "$PILE/scripts/$U.$t" "$f"; done
    systemctl daemon-reload; systemctl enable --now $U.timer
    systemctl list-timers $U.timer --no-pager; echo "retour : $0 --retour" ;;
  --retour)
    systemctl disable --now $U.timer 2>/dev/null || true; systemctl stop $U.service 2>/dev/null || true
    rm -f /etc/systemd/system/$U.service /etc/systemd/system/$U.timer; systemctl daemon-reload
    echo "minuterie retirée ; état gardé dans /var/lib/media-ecran-noir/" ;;
  *) echo "usage : $0 --simuler | --appliquer | --retour" >&2; exit 2 ;;
esac
