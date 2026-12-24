#!/bin/bash
# Recharge le skin (ReloadSkin) dès que l'écran de la box est au repos (économiseur ou 10 min sans appui) ET qu'aucune lecture n'est en cours, sous KODI-VERROU. 3 h au plus.
# revue-pm I-3/M-17 : kodi-ecran-repos.py exige désormais lecture vide ; la garde est revérifiée APRÈS la prise du verrou ; le verrou est rendu même si ssh se bloque ou si on tue le script.
P=/srv/media-stack; V=$P/KODI-VERROU; D=$(dirname "$0"); PRIS=0
trap '[[ $PRIS == 1 ]] && grep -q "^reloadskin-seance pid $$ " $V 2>/dev/null && rm -f $V' EXIT
trap 'exit 143' TERM INT
for i in $(seq 1 2160); do
  if python3 -I $P/scripts/kodi-ecran-repos.py && python3 -I $D/kodi-rpc.py Player.GetActivePlayers | grep -q '"result": \[\]'; then
    if ( set -o noclobber; echo "reloadskin-seance pid $$ $(date '+%F %T')" > $V ) 2>/dev/null; then
      PRIS=1
      if python3 -I $P/scripts/kodi-ecran-repos.py; then
        timeout 30 $D/kodi-rssh.sh 'kodi-send --action="ReloadSkin()" >/dev/null 2>&1'; echo "ReloadSkin fait $(date +%T)"; exit 0
      fi
      rm -f $V; PRIS=0
    fi
  fi
  sleep 5
done
echo "abandon : écran jamais au repos"
