#!/usr/bin/env bash
# Garde de /dev/null (22/12/2026) : le 19/12 vers 22:29 (démarrage), /dev/null s'est retrouvé media:media 0664,
# ce qui a fini par casser la session graphique et le bureau à distance. Toutes les minutes : si /dev/null n'est plus
# root:root 0666 caractère 1:3, on le remet en état, on garde une trace (processus en cours, journal récent) et on alerte.
# Modes : --verifier (lecture seule, code 1 si anomalie) | --appliquer (corrige) ; retour : systemctl disable --now media-garde-devnull.timer
set -euo pipefail
MODE="${1:---verifier}"
etat=$(stat -c '%U:%G %a %t:%T %F' /dev/null)
attendu="root:root 666 1:3 character special file"
[[ "$etat" == "$attendu" ]] && exit 0
echo "ANOMALIE /dev/null : $etat (attendu : $attendu)"
[[ "$MODE" == --appliquer ]] || exit 1
D=/var/lib/media-garde-devnull; mkdir -p "$D"; f="$D/preuve-$(date +%Y%m%d-%H%M%S).txt"
{ echo "état trouvé : $etat"; date -Is; echo "--- processus"; ps -eo pid,ppid,user,etime,cmd --sort=start_time | tail -60
  echo "--- journal 10 min"; journalctl --since "-10 min" --no-pager 2>/dev/null | tail -200; } > "$f" 2>&1 || true
if [[ "$etat" == *"character special file"* && "$etat" == *" 1:3 "* ]]; then chown root:root /dev/null; chmod 666 /dev/null
else rm -f /dev/null; mknod -m 666 /dev/null c 1 3; fi
echo "corrigé : $(stat -c '%U:%G %a' /dev/null) ; preuve : $f"
# liens-tailscale-20261225 : envoi par le point commun (politique : machinerie, sujet du bilan de jour comme de nuit ; jamais le téléphone).
# Le jeton est lu par lib_commun. Notification impossible : la réparation est faite, on le dit seulement dans le journal.
printf '%s' "/dev/null avait été modifié ($etat) : remis en état, preuve $f" |
  timeout 40 python3 -I /srv/media-stack/scripts/lib_commun.py ntfy "Réparé : /dev/null" --priorite 2 --categorie repare ||
  echo "notification non envoyée (réparation faite)" >&2
