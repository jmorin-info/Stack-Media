#!/bin/bash
# usage: retry.sh logfile cmd...   relance tant que la sortie dit "KODI-VERROU présent" ou "verrou pris entre-temps"
log=$1; shift
for i in $(seq 1 400); do
  "$@" > $log 2>&1 && { echo OK >> $log; exit 0; }
  grep -q 'KODI-VERROU présent\|verrou pris entre-temps\|KODI-VERROU tenu' $log || { echo "ECHEC non lié au verrou" >> $log; exit 1; }
  sleep 1
done
echo "TIMEOUT verrou" >> $log
