#!/usr/bin/env bash
# Prérequis de la pile média (appelé par media-stack.service).
#   attendre           : attend (borné) Docker, l'IP LAN sur enp4s0, le pool mergerfs et .cache-debrid ; exit 1 au dépassement
#   nettoyer-montage   : démonte le FUSE AllDebrid orphelin (Transport endpoint is not connected) si Decypharr ne tourne pas
#   --simuler          : (en 2e argument ou seul) affiche l'état des prérequis sans attendre ni démonter
# Variables : MEDIA_ATTENTE_MAX (secondes, défaut 120)
set -euo pipefail
PILE=/srv/media-stack
IFACE=${MEDIA_IFACE:-enp4s0}
MAX=${MEDIA_ATTENTE_MAX:-120}
envv() { sed -n "s/^$1=//p" "$PILE/.env" | tail -1; }
LAN_IP=$(envv LAN_IP); LIB=$(envv LIBRARY_ROOT); DEB=$(envv DEBRID_MOUNT)
[[ -n $LAN_IP && -n $LIB && -n $DEB ]] || { echo "variables LAN_IP/LIBRARY_ROOT/DEBRID_MOUNT introuvables dans $PILE/.env" >&2; exit 2; }
MNT="$DEB/alldebrid"
CMD=${1:-}; SIM=0; [[ ${2:-} == --simuler || $CMD == --simuler ]] && SIM=1
[[ $CMD == --simuler ]] && CMD=attendre

ok_docker() { docker info >/dev/null 2>&1; }
ok_ip()     { ip -4 -o addr show dev "$IFACE" 2>/dev/null | grep -q " ${LAN_IP}/"; }
ok_pool()   { mountpoint -q "$LIB" && [[ -d $LIB/.cache-debrid ]]; }

nettoyer_montage() {
  local i
  for i in 1 2 3; do
    findmnt -n "$MNT" >/dev/null 2>&1 || { echo "montage AllDebrid : rien à démonter"; return 0; }
    if [[ $(docker inspect -f '{{.State.Running}}' media-decypharr 2>/dev/null || echo false) == true ]]; then
      echo "Decypharr tourne : montage conservé"; return 0
    fi
    if (( SIM )); then echo "[simulation] fusermount3 -uz $MNT || umount -l $MNT"; return 0; fi
    echo "démontage du montage FUSE orphelin $MNT (essai $i)"
    fusermount3 -uz "$MNT" 2>/dev/null || umount -l "$MNT" 2>/dev/null || true
  done
  findmnt -n "$MNT" >/dev/null 2>&1 && { echo "ATTENTION : $MNT toujours monté" >&2; return 1; } || return 0
}

case "$CMD" in
  attendre)
    if (( SIM )); then
      for t in docker ip pool; do if "ok_$t"; then echo "prérequis $t : OK"; else echo "prérequis $t : ABSENT"; fi; done
      nettoyer_montage; exit 0
    fi
    deadline=$(( SECONDS + MAX ))
    while :; do
      miss=()
      ok_docker || miss+=("docker"); ok_ip || miss+=("IP $LAN_IP sur $IFACE"); ok_pool || miss+=("pool $LIB (+ .cache-debrid)")
      (( ${#miss[@]} == 0 )) && break
      if (( SECONDS >= deadline )); then echo "prérequis absents après ${MAX}s : ${miss[*]}" >&2; exit 1; fi
      echo "attente (${miss[*]}) ..."; sleep 3
    done
    echo "prérequis réunis après ${SECONDS}s"
    # un FUSE orphelin d'un arrêt brutal ferait échouer Decypharr/les liaisons rslave : on le retire avant le up
    if findmnt -n "$MNT" >/dev/null 2>&1 && ! timeout 5 stat "$MNT" >/dev/null 2>&1; then nettoyer_montage || true; fi
    ;;
  nettoyer-montage) nettoyer_montage ;;
  *) echo "usage : $0 attendre|nettoyer-montage [--simuler]" >&2; exit 2 ;;
esac
