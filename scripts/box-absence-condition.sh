#!/usr/bin/env bash
# box-absence-condition.sh UNITE : ExecCondition des unités qui parlent à la box (chantier box-absence-20261224, accord de jmorin du 24/12/2026).
#   code 0 = l'unité tourne ; code 1 = l'unité est SAUTÉE sans échec (systemd : « skipped », ni OnFailure ni alerte).
# Sautée si : config/BOX-ABSENTE existe (pause d'absence) ;
#             ou la pause a été levée à la main (rm) et la sonde n'est pas encore passée (en-pause présent) : seule la file de la bibliothèque repart ;
#             ou la reprise date de moins que le décalage de l'unité : les rattrapages repartent DANS L'ORDRE et ÉTALÉS (jamais vingt tâches la même minute).
# Lecture de fichiers seulement, aucune requête réseau, rien d'écrit. Variables d'essai : BOX_ABSENCE_INTERRUPTEUR, BOX_ABSENCE_ETAT, BOX_ABSENCE_MAINTENANT.
set -uo pipefail
U=${1:-}; U=${U%.service}
INTERRUPTEUR=${BOX_ABSENCE_INTERRUPTEUR:-/srv/media-stack/config/BOX-ABSENTE}
ETAT=${BOX_ABSENCE_ETAT:-/var/lib/media-box-absence}
[[ -e $INTERRUPTEUR ]] && exit 1
# décalage (minutes après la reprise) : l'ordre des rattrapages ; l'écran noir attend 30 min (jamais de cycle HDMI ni de redémarrage juste après un retour)
case $U in
  media-kodi-biblio) D=0 ;;        # file de la bibliothèque (imports, renommages) : d'abord
  media-vus) D=2 ;;                # vu / non vu demandés dans la page
  media-notes-synchro) D=4 ;;
  media-kodi-maliste) D=6 ;;
  media-journal-visionnage) D=8 ;;
  media-pistes-observation) D=10 ;;
  media-box-telemetrie) D=12 ;;
  media-kodi-fonds) D=14 ;;
  media-box-sauvegarde) D=16 ;;
  media-kodi-nettoyage) D=18 ;;
  media-trident-kodi) D=20 ;;
  media-kodi-rattrapage) D=22 ;;
  media-controle-interface) D=24 ;;
  media-trailarr-kodi) D=26 ;;
  media-seance) D=28 ;;
  media-ecran-noir) D=30 ;;
  *) D=0 ;;
esac
if [[ -e $ETAT/en-pause ]]; then (( D == 0 )) && exit 0 || exit 1; fi
if [[ -r $ETAT/reprise ]]; then
  R=$(head -c 20 "$ETAT/reprise" | tr -cd '0-9'); N=${BOX_ABSENCE_MAINTENANT:-$(date +%s)}
  [[ -n $R ]] && (( N < R + D * 60 )) && exit 1
fi
exit 0
