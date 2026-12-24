#!/usr/bin/env bash
# vague-22-12-pose.sh : pose différée du 22/12/2026, lancée par systemd-run (unité media-vague-2212) via kodi-attendre-libre.py (box libre : aucune lecture + IdleTime 120).
# Ordre : captures avant -> 1) af3-patchs --appliquer (ligne technique ; ReloadSkin unique, gardé par kodi-ecran-repos.py dans l'outil) puis --verifier
#         -> 2) box-hdmi-garde --appliquer + --verifier -> 3) box-bouton-marche --appliquer -> captures après -> retour à l'accueil.
# Chaque étape est gardée seule (relit lecture/inactivité) : si la télécommande reprend, l'étape refuse et la suite s'arrête.
set -uo pipefail
P=/srv/media-stack; cd $P; C=$P/plan/am6b/captures/design-20261220; LOG=$P/plan/am6b/vague-22-12-pose.log
exec >>"$LOG" 2>&1; echo "=== $(date '+%F %T') début"
cap() { timeout 120 python3 -I scripts/kodi-design.py --nav "$1" "${@:2}" || echo "capture $1 : échec non bloquant"; }
fiche() { cap "$1" 'GUI.ActivateWindow={"window":"videos","parameters":["videodb://movies/titles/"]}' Input.Down Input.Info; }
fiche avant-ligne-tech
cap avant-ligne-tech-accueil 'GUI.ActivateWindow={"window":"home"}'
attendre_repos() { for _ in $(seq 1 90); do python3 -I scripts/kodi-ecran-repos.py && return 0; sleep 20; done; return 1; }   # jusqu'à 30 min
echo "--- 1) af3-patchs"; scripts/af3-patchs.sh --verifier | tail -5
attendre_repos || echo "écran jamais au repos (30 min) : poursuite, le skin sera rechargé plus tard"
scripts/af3-patchs.sh --appliquer | tee /dev/shm/vague-af3.out || { echo "af3-patchs --appliquer : échec/refus, arrêt"; exit 1; }
if grep -q "NON fait" /dev/shm/vague-af3.out; then   # un seul ReloadSkin, différé jusqu'à l'écran au repos
  attendre_repos && ! [[ -e KODI-VERROU ]] && { echo "ReloadSkin différé"; outils/box/kodi-rssh.sh 'kodi-send --action="ReloadSkin()"' </dev/null; sleep 10; } || echo "ReloadSkin toujours non fait"
fi
scripts/af3-patchs.sh --verifier | tail -6
fiche apres-ligne-tech
echo "--- 2) hdmi-garde"; scripts/box-hdmi-garde.sh --appliquer && scripts/box-hdmi-garde.sh --verifier
echo "--- 3) bouton marche"; scripts/box-bouton-marche.sh --appliquer && scripts/box-bouton-marche.sh --verifier
timeout 60 python3 -I scripts/kodi-design.py --nav accueil-final 'GUI.ActivateWindow={"window":"home"}' || true
echo "=== $(date '+%F %T') fin"
