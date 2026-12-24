#!/usr/bin/env bash
# fiabilite-disques-20261223.sh : pose (ou retire) la veille des disques et la garde « disques présents » (plan/FIABILITE-DISQUES-20261223.md).
#   --simuler    dit ce qui serait posé ; n'écrit rien
#   --appliquer  copie datée de l'existant, puis : unités media-disques-veille.service et media-disques-releve.{service,timer},
#                fichiers d'ajustement 40-disques-20261223.conf (garde) sur les unités d'écriture, dossiers sous-jacents des points de montage
#                du Trident et du disque WD rendus immuables (chattr +i, vu par un montage privé de « / » : aucun démontage), daemon-reload,
#                démarrage de la veille et du relevé. Ne démarre ni n'arrête aucune tâche de la pile ; ne touche à aucun conteneur.
#   --retour     retire tout ce qui précède (unités, fichiers d'ajustement, drapeaux immuables), daemon-reload ; l'état de la veille est
#                gardé en copie. Le code (scripts/*.py) se retire par git revert du commit du chantier.
set -euo pipefail
export LC_ALL=C.UTF-8
PILE=/srv/media-stack
S=$PILE/scripts
U=/etc/systemd/system
SAUV=/var/lib/autre-service/sauvegardes/fiabilite-disques-20261223
DROPIN=40-disques-20261223.conf
NOUVELLES=(media-disques-veille.service media-disques-releve.service media-disques-releve.timer)
IMMUABLES=(/srv/media/trident /mnt/media/hdd-wd6t)   # dossiers SOUS les points de montage (sur le disque système)

mode=${1:-}
case $mode in --simuler|--appliquer|--retour) ;; *) echo "usage : $0 --simuler | --appliquer | --retour" >&2; exit 2;; esac
run() { if [[ $mode == --simuler ]]; then echo "[simulation] $*"; else echo "+ $*"; "$@"; fi; }

gardees() { for d in "$S"/media-*.service.d; do [[ -f $d/$DROPIN ]] && basename "$d" .d; done; }

# chattr sur le dossier SOUS un point de montage : vu par un montage lié de « / » dans un espace de montage privé (rien ne change ailleurs)
sous_montage() {   # $1 = +i ou -i
  local op=$1 cible
  for cible in "${IMMUABLES[@]}"; do
    if [[ $mode == --simuler ]]; then echo "[simulation] chattr $op (dossier sous le point de montage) $cible"; continue; fi
    unshare -m --propagation private sh -c 'set -e; r=$(mktemp -d /run/fiabilite-racine.XXXXXX); mount --bind / "$r"; chattr '"$op"' "$r'"$cible"'"; lsattr -d "$r'"$cible"'"; umount "$r"; rmdir "$r"'
  done
}

if [[ $mode == --retour ]]; then
  R=$SAUV/retour-$(date +%Y%m%d-%H%M%S); mkdir -p "$R"
  [[ -d /var/lib/media-disques ]] && cp -a /var/lib/media-disques "$R/" || true
  run systemctl disable --now media-disques-veille.service media-disques-releve.timer || true
  for f in "${NOUVELLES[@]}"; do [[ -f $U/$f ]] && run rm -f "$U/$f"; done
  for u in $(gardees); do [[ -f $U/$u.d/$DROPIN ]] && run rm -f "$U/$u.d/$DROPIN"; done
  sous_montage -i
  run systemctl daemon-reload
  echo "Retour fait. Code : git -C $PILE revert <commit fiabilite-disques-20261223> (ou copies dans $SAUV/avant/scripts)."
  exit 0
fi

# ---- --simuler / --appliquer
for f in "$S"/disques-veille.py "${NOUVELLES[@]/#/$S/}"; do [[ -f $f ]] || { echo "manquant : $f" >&2; exit 1; }; done
python3 -m py_compile "$S/disques-veille.py"
echo "Unités gardées ($(gardees | wc -l)) : $(gardees | sed 's/^media-//; s/\.service$//' | tr '\n' ' ')"
if [[ $mode == --appliquer ]]; then
  A=$SAUV/avant/systemd; mkdir -p "$A"
  for u in $(gardees); do systemctl cat "$u" > "$A/$u.avant.txt" 2>/dev/null || true; done
  for c in "${IMMUABLES[@]}"; do echo "$c : drapeaux avant = $(unshare -m --propagation private sh -c 'r=$(mktemp -d /run/fiabilite-racine.XXXXXX); mount --bind / "$r"; lsattr -d "$r'"$c"'" | cut -d" " -f1; umount "$r"; rmdir "$r"')"; done > "$SAUV/avant/drapeaux-immuables.txt"
  echo "copie datée : $SAUV/avant"
fi
for f in "${NOUVELLES[@]}"; do run install -m 0644 "$S/$f" "$U/$f"; done
for u in $(gardees); do run install -D -m 0644 "$S/$u.d/$DROPIN" "$U/$u.d/$DROPIN"; done
sous_montage +i
run systemctl daemon-reload
run systemctl enable --now media-disques-releve.timer
run systemctl enable --now media-disques-veille.service
[[ $mode == --appliquer ]] && { python3 -I "$S/disques-veille.py" --releve --appliquer; sleep 3; systemctl is-active media-disques-veille.service; }
echo "Fait ($mode). Retour : $0 --retour"
