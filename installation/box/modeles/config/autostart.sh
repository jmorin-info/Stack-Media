#!/bin/sh
# autostart.sh (kit box) : lancé par CoreELEC AVANT Kodi.
# 1. Attend que le réseau soit stable (une seule interface avec une adresse IPv4, identique pendant 5 s, 30 s au plus) :
#    sinon Kodi peut ouvrir ses accès au serveur (SMB) par une interface qui disparaît ensuite (partages absents quelques minutes).
# 2. Économie d'énergie du Wi-Fi désactivée (si Wi-Fi).
# 3. Profil Kodi au démarrage : toujours le profil principal (Kodi reprendrait sinon le dernier profil utilisé, par exemple Enfants).
# Retour arrière : installer-box.sh --retour, ou supprimer ce fichier.
LOG=/storage/.kit-maison/autostart.log
mkdir -p /storage/.kit-maison
t=0; stable=0; prev=""
while [ $t -lt 30 ]; do
  cur=""
  for i in wlan0 eth0; do ip addr show dev $i 2>/dev/null | grep -q "inet " && cur="$cur$i "; done
  case "$cur" in
    "wlan0 "|"eth0 ") if [ "$cur" = "$prev" ]; then stable=$((stable+1)); else stable=1; fi ;;
    *) stable=0 ;;
  esac
  prev="$cur"
  [ $stable -ge 5 ] && break
  sleep 1; t=$((t+1))
done
iw dev wlan0 set power_save off 2>/dev/null
[ -f "$LOG" ] && [ "$(wc -c < "$LOG")" -gt 65536 ] && tail -n 200 "$LOG" > "$LOG.n" && mv "$LOG.n" "$LOG"
echo "$(date '+%F %T') réseau [$cur] stable=${stable}s attente=${t}s" >> $LOG
sed -i "s#<lastloaded>[0-9]*</lastloaded>#<lastloaded>1</lastloaded>#" /storage/.kodi/userdata/profiles.xml 2>/dev/null
exit 0
