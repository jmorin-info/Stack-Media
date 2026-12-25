#!/usr/bin/env bash
# V1-13 (B1-06) : noms Decypharr et Cleanuparr. Contrôle de l'acceptation et retour arrière.
#   --controle [--ntfy]        lecture seule : « manual import failed » Decypharr, strikes/retraits Cleanuparr,
#                              liste noire Radarr, éléments bloqués dans la file Radarr, depuis T0 (18/12/2026 18:28)
#   --simuler                  affiche ce que ferait --retour (rien n'est écrit)
#   --retour <dossier>         remet les motifs Cleanuparr et la règle Decypharr d'avant (copies de <dossier>),
#                              redémarre Decypharr seulement si Kodi ne lit rien. La liste noire Radarr ne se recrée
#                              pas par l'API : voir GUIDE.md (V1-13).
# Secrets lus dans secrets/apps.env, jamais affichés.
set -euo pipefail
PILE=/srv/media-stack
T0_LOCAL="2026-12-18 18:28"          # Decypharr journalise en heure locale
T0_UTC="2026-12-18 17:28"            # Cleanuparr et Radarr en UTC
set -a; . "$PILE/secrets/apps.env"; set +a
R() { curl -sS -m 30 -H "X-Api-Key: $RADARR_API_KEY" "http://127.0.0.1:7878/api/v3/$1"; }

jeton_cleanuparr() {
  jq -n --arg u "$MEDIA_WEB_USER" --arg p "$MEDIA_WEB_PASSWORD" '{username:$u,password:$p}' |
    curl -sS -m 20 -X POST -H 'Content-Type: application/json' --data @- http://127.0.0.1:11011/api/auth/login |
    jq -r '.tokens.accessToken'
}

controle() {
  local echecs strikes retraits liste bloques msg
  echecs=$(awk -v t="$T0_LOCAL" 'substr($0,1,16) >= t' "$PILE/config/decypharr/logs/decypharr.log" | grep -c -i "manual import failed" || true)
  strikes=$(sqlite3 "file:$PILE/config/cleanuparr/events.db?mode=ro" \
    "select count(*) from events where event_type='failedimportstrike' and timestamp >= '$T0_UTC'")
  retraits=$(sqlite3 "file:$PILE/config/cleanuparr/events.db?mode=ro" \
    "select count(*) from events where event_type='queueitemdeleted' and delete_reason='failedimport' and timestamp >= '$T0_UTC'")
  liste=$(R "blocklist?page=1&pageSize=1" | jq '.totalRecords')
  bloques=$(R "queue?page=1&pageSize=200" | jq '[.records[]|select(.trackedDownloadState=="importBlocked" or .trackedDownloadState=="importPending")]|length')
  msg="V1-13 depuis le $T0_LOCAL : manual import failed=$echecs ; Cleanuparr strikes import=$strikes, retraits=$retraits ; liste noire Radarr=$liste ; file Radarr bloquée=$bloques"
  echo "$msg"
  R "queue?page=1&pageSize=200&includeMovie=true" | jq -r '.records[]|select(.trackedDownloadState=="importBlocked" or .trackedDownloadState=="importPending")|"  bloqué : \(.movie.title) | \(.title) | \([.statusMessages[]?.messages[]?]|join(" / "))"'
  if [[ ${1:-} == --ntfy ]]; then
    # liens-tailscale-20261225 : envoi par le point commun (politique : machinerie, sujet du bilan ; jamais le téléphone)
    printf '%s' "$msg" | timeout 40 python3 -I "$PILE/scripts/lib_commun.py" ntfy "Contrôle V1-13 (72 h)" --categorie discret ||
      echo "notification non envoyée" >&2
  fi
}

retour() {
  local d=${1:?dossier de sauvegarde manquant} simuler=${2:-non} t lecteurs
  [[ -f $d/cleanuparr-queue_cleaner-avant.json && -f $d/decypharr-config.json.avant ]] || { echo "copies absentes dans $d" >&2; exit 1; }
  echo "Cleanuparr : motifs remis à $(jq -c '.failedImport.patterns' "$d/cleanuparr-queue_cleaner-avant.json")"
  echo "Decypharr  : règle matched_by_id remise à $(jq -c '.queue_cleanup.rules[]|select(.id=="matched_by_id")' "$d/decypharr-config.json.avant")"
  [[ $simuler == oui ]] && { echo "(simulation : rien n'est écrit)"; return; }
  t=$(jeton_cleanuparr)
  curl -sS -m 20 -X PUT -H "Authorization: Bearer $t" -H 'Content-Type: application/json' \
    --data @"$d/cleanuparr-queue_cleaner-avant.json" http://127.0.0.1:11011/api/configuration/queue_cleaner; echo
  lecteurs=$(curl -sS -m 5 -u "$KODI_WEB_USER:$KODI_WEB_PASSWORD" -H 'Content-Type: application/json' \
    -d '{"jsonrpc":"2.0","id":1,"method":"Player.GetActivePlayers"}' http://10.0.0.20:8080/jsonrpc | jq -c '.result' || echo inconnu)
  if [[ $lecteurs != "[]" ]]; then echo "Kodi lit ($lecteurs) : Decypharr non modifié, relancer --retour plus tard" >&2; exit 2; fi
  cp -a "$PILE/config/decypharr/config.json" "$d/decypharr-config.json.avant-retour-$(date +%Y%m%d-%H%M%S)"
  cat "$d/decypharr-config.json.avant" > "$PILE/config/decypharr/config.json"
  docker compose -p media --project-directory "$PILE" restart decypharr
  echo "Contrôle : ls /srv/media/debrid/alldebrid/__all__ | wc -l (montage revenu en ~15 s le 18/12)"
}

case ${1:-} in
  --controle) controle "${2:-}" ;;
  --simuler)  retour "${2:-$PILE/sauvegardes/mise-en-oeuvre-20261218/V1-13-182551}" oui ;;
  --retour)   retour "${2:?dossier}" ;;
  *) echo "modes : --controle [--ntfy] | --simuler [dossier] | --retour <dossier>" >&2; exit 64 ;;
esac
