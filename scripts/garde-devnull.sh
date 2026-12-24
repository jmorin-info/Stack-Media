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
if [[ -r /srv/media-stack/secrets/apps.env ]]; then set -a; . /srv/media-stack/secrets/apps.env; set +a
  U="${NTFY_URL_INTERNE:-${NTFY_URL_LAN:-}}"; [[ -n "$U" ]] && curl -s -m 8 ${NTFY_TOKEN:+-H "Authorization: Bearer $NTFY_TOKEN"} -H "Title: =?UTF-8?B?$(printf %s "Réparé : /dev/null" | base64 -w0)?=" -H "Priority: 2" -H "Tags: repare" -H "Icon: https://station.exemple.ts.net:3010/icons/notif-repare.png" -d "/dev/null avait été modifié ($etat) : remis en état, preuve $f" "$U/${NTFY_TOPIC:-media}" >/dev/null || true; fi
