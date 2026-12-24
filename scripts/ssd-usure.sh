#!/usr/bin/env bash
# Contrôle hebdomadaire de l'usure des NVMe (smartctl) : pourcentage utilisé, données écrites, erreurs, température, réserve.
# Historique dans /var/lib/media-ssd-usure/historique.csv ; alerte ntfy (sujet « media ») au-delà des seuils.
# usage : ssd-usure.sh [--verifier]   (--verifier : affiche seulement, n'écrit ni historique ni alerte)
# Le jeton ntfy est lu dans secrets/apps.env et passé à curl par l'entrée standard (jamais en ligne de commande).
# Retour arrière : systemctl disable --now media-ssd-usure.timer ; rm /etc/systemd/system/media-ssd-usure.{service,timer}
set -euo pipefail
export LC_ALL=C
MODE=${1:-}
DEVS=${SSD_DEVS:-"/dev/nvme1n1 /dev/nvme0n1"}
# Seuils (alerte si dépassé) : usage % / réserve % (en dessous) / température °C / médias-erreurs (hausse) / écriture Go par jour (moyenne 7 j)
S_USE=${S_USE:-20}; S_SPARE=${S_SPARE:-50}; S_TEMP=${S_TEMP:-70}; S_GOJ=${S_GOJ:-150}
H=/var/lib/media-ssd-usure/historique.csv
[[ $MODE == --verifier ]] || { mkdir -p "${H%/*}"; [[ -f $H ]] || echo "date,dev,pct_utilise,ecrit_to,reserve_pct,erreurs_media,temp_c,heures,critique" > "$H"; }
ALERTES=()
for d in $DEVS; do
  [[ -e $d ]] || continue
  j=$(smartctl -j -a "$d" 2>/dev/null || true)
  read -r pct ecrit spare err temp heures crit < <(printf '%s' "$j" | python3 -I -c '
import sys,json
l=json.load(sys.stdin)["nvme_smart_health_information_log"]
print(l["percentage_used"],round(l["data_units_written"]*512000/1e12,2),l["available_spare"],l["media_errors"],l["temperature"],l["power_on_hours"],l["critical_warning"])')
  prev_err=0; prev=""
  [[ -f $H ]] && prev=$({ grep ",$d," "$H" || true; } | tail -1)
  [[ -n $prev ]] && prev_err=$(cut -d, -f6 <<<"$prev")
  # débit moyen depuis la ligne la plus proche de 7 jours
  goj="n/d"
  if [[ -f $H ]]; then
    ref=$({ grep ",$d," "$H" || true; } | awk -F, -v lim="$(date -d '-6 days' +%F)" '$1<=lim{l=$0} END{print l}' || true)
    if [[ -n $ref ]]; then
      goj=$(python3 -I -c '
import sys,datetime as D
r=sys.argv[1].split(",");to=float(sys.argv[2])
dj=max((D.date.today()-D.date.fromisoformat(r[0][:10])).days,1)
print(round((to-float(r[3]))*1000/dj))' "$ref" "$ecrit")
    fi
  fi
  printf '%s : utilise %s %%, ecrit %s To, reserve %s %%, erreurs media %s, %s C, %s h, avertissement %s, debit 7 j %s Go/j\n' "$d" "$pct" "$ecrit" "$spare" "$err" "$temp" "$heures" "$crit" "$goj"
  (( pct >= S_USE )) && ALERTES+=("$d : usure $pct % (seuil $S_USE)")
  (( spare < S_SPARE )) && ALERTES+=("$d : reserve $spare % (seuil $S_SPARE)")
  (( temp >= S_TEMP )) && ALERTES+=("$d : temperature $temp C (seuil $S_TEMP)")
  (( err > prev_err )) && ALERTES+=("$d : erreurs media $prev_err -> $err")
  (( crit != 0 )) && ALERTES+=("$d : avertissement critique SMART $crit")
  [[ $goj != n/d ]] && (( goj >= S_GOJ )) && ALERTES+=("$d : ecriture $goj Go/j en moyenne sur 7 j (seuil $S_GOJ)")
  [[ $MODE == --verifier ]] || echo "$(date +%F),$d,$pct,$ecrit,$spare,$err,$temp,$heures,$crit" >> "$H"
done
[[ $MODE == --verifier ]] && exit 0
if (( ${#ALERTES[@]} )); then
  NTFY_TOKEN=; NTFY_TOPIC=media
  while IFS='=' read -r k v; do case $k in NTFY_TOKEN|NTFY_TOPIC) printf -v "$k" '%s' "$v";; esac; done < <(grep -E '^NTFY_(TOKEN|TOPIC)=' /srv/media-stack/secrets/apps.env)
  [[ -n $NTFY_TOKEN ]] || { echo "jeton ntfy absent" >&2; exit 1; }
  M="Usure SSD sur $(hostname) le $(date '+%d/%m/%Y') :"$'\n'"$(printf -- '- %s\n' "${ALERTES[@]}")"
  # 2e passe homepage-ntfy-20261222 : titre harmonisé et lien vers Homepage par lib_commun.ntfy ; repli : envoi direct d'avant
  printf '%s' "$M" | timeout 40 python3 -I /srv/media-stack/scripts/lib_commun.py ntfy "SSD : seuil d'usure dépassé" --priorite 4 ||
  printf 'header = "Authorization: Bearer %s"\n' "$NTFY_TOKEN" |
    curl -sS --max-time 20 --retry 2 -K - -o /dev/null -H "Title: Usure SSD : seuil depasse" -H "Priority: 4" -H "Tags: floppy_disk,warning" -d "$M" "http://127.0.0.1:2586/$NTFY_TOPIC"
  echo "alerte envoyee (${#ALERTES[@]})"
fi
