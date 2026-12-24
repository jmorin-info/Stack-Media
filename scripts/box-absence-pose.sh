#!/usr/bin/env bash
# box-absence-pose.sh : pose des drop-ins « pause d'absence » et de la sonde de retour (chantier box-absence-20261224, accord de jmorin du 24/12/2026).
#   --simuler   dit ce qui serait posé, ne change rien
#   --appliquer pose les 16 drop-ins ExecCondition, media-box-sonde.{service,timer}, /var/lib/media-box-absence ; daemon-reload ; minuterie activée
#   --retour    lève la pause si elle est posée, retire drop-ins et sonde, daemon-reload (état d'avant)
# La pause elle-même se met avec scripts/box-absence.py --appliquer et se lève avec --retour (ou rm config/BOX-ABSENTE).
set -euo pipefail
PILE=/srv/media-stack; S=$PILE/scripts; SD=/etc/systemd/system; NOM=70-box-absence-20261224.conf
SAUV=/var/lib/autre-service/sauvegardes/box-absence-20261224/pose-$(date +%Y%m%d-%H%M%S)
UNITES=(kodi-biblio vus notes-synchro kodi-maliste journal-visionnage pistes-observation box-telemetrie kodi-fonds box-sauvegarde
        kodi-nettoyage trident-kodi kodi-rattrapage controle-interface trailarr-kodi seance ecran-noir)
MODE=${1:-}
case $MODE in --simuler|--appliquer|--retour) ;; *) echo "usage : $0 --simuler | --appliquer | --retour" >&2; exit 2 ;; esac
verifier() {
  local ko=0 u
  for u in "${UNITES[@]}"; do cmp -s "$S/media-$u.service.d/$NOM" "$SD/media-$u.service.d/$NOM" || { echo "ÉCART : media-$u"; ko=1; }; done
  for u in media-box-sonde.service media-box-sonde.timer; do cmp -s "$S/$u" "$SD/$u" || { echo "ÉCART : $u"; ko=1; }; done
  n=$(systemctl list-units 'media-*' --state=failed --no-legend --plain | wc -l); echo "unités media-* en échec : $n"
  return $ko
}
if [[ $MODE == --simuler ]]; then
  for u in "${UNITES[@]}"; do echo "poserait $SD/media-$u.service.d/$NOM"; done
  echo "poserait $SD/media-box-sonde.service, .timer (activée), /var/lib/media-box-absence"; exit 0
fi
mkdir -p "$SAUV"
for u in "${UNITES[@]}"; do [[ -d $SD/media-$u.service.d ]] && cp -a "$SD/media-$u.service.d" "$SAUV/" || true; done
if [[ $MODE == --appliquer ]]; then
  install -d -m 0755 /var/lib/media-box-absence
  for u in "${UNITES[@]}"; do install -D -m 0644 "$S/media-$u.service.d/$NOM" "$SD/media-$u.service.d/$NOM"; done
  install -m 0644 "$S/media-box-sonde.service" "$S/media-box-sonde.timer" "$SD/"
  systemctl daemon-reload
  systemctl enable --now media-box-sonde.timer
  verifier && echo "posé (copie d'avant : $SAUV)"
else
  if [[ -e $PILE/config/BOX-ABSENTE || -e /var/lib/media-box-absence/en-pause ]]; then python3 -I "$S/box-absence.py" --retour; fi
  systemctl disable --now media-box-sonde.timer 2>/dev/null || true
  rm -f "$SD/media-box-sonde.service" "$SD/media-box-sonde.timer"
  for u in "${UNITES[@]}"; do rm -f "$SD/media-$u.service.d/$NOM"; rmdir "$SD/media-$u.service.d" 2>/dev/null || true; done
  systemctl daemon-reload
  echo "retiré (copie d'avant : $SAUV) ; unités media-* en échec : $(systemctl list-units 'media-*' --state=failed --no-legend --plain | wc -l)"
fi
