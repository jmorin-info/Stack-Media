#!/usr/bin/env bash
# Bilan, alertes et nettoyage de la pile media (ntfy, sujet « media »). LECTURE SEULE sur les applis (API GET) ; aucune action sur les *arr, Bazarr, Decypharr.
#   bilan-media.sh --simuler               bilan complet affiche, RIEN n'est envoye, aucun etat ecrit
#   bilan-media.sh --appliquer             bilan complet envoye sur ntfy (priorite haute s'il y a un probleme) ; met a jour l'etat de la box
#   bilan-media.sh --alertes [--simuler]   alertes ciblees : n'envoie QUE si un seuil est franchi (rien sinon) ; --simuler = affiche seulement
#   bilan-media.sh --test-alerte           envoie une alerte de test (aucun probleme reel)
#   bilan-media.sh --nettoyer --simuler|--appliquer   supprime les « avant » de plus de 30 jours (liste fermee plus bas) et verifie les journaux Docker
# Secrets : lus dans secrets/apps.env et secrets/media.env, passes a curl par l'entree standard (jamais en argument), jamais affiches ;
#   le message est de plus filtre (toute valeur de cle/jeton connue est remplacee par ***).
# Etat : /var/lib/media-bilan/ (700) ; box.ko_depuis = debut de l'indisponibilite observee de la box (seuil d'alerte : 24 h, tolerance 5 min).
# Tests de disques longs (RETRAIT-SDE) : etat lu dans $ETAT/test-sde.etat et test-sdc.etat (voir check_tests_disques).
# Variables (tests) : MEDIA_BILAN_ETAT, MEDIA_BILAN_NTFY (URL de base, defaut http://127.0.0.1:2586), MEDIA_BILAN_BOX, MEDIA_BILAN_BOX_CPL.
# Box AM6B+ (14/12/2026) : sante en lecture seule (SoC, uptime, /storage, plantages Kodi 7 j, versions CoreELEC/Kodi), Wi-Fi (COREELEC_HOST) ou CPL
#   (COREELEC_HOST_SECOURS si configure : alerte si > 24 h sur le CPL, etat $ETAT/box.cpl_depuis), age de la derniere sauvegarde de la box ($ETAT/box-sauvegarde.etat).
# Veille CoreELEC pannal (13/12/2026) : releases de github.com/pannal/CoreELEC + tickets #159/#154/#161 (API GitHub publique, sans jeton) ; etat dans
#   $ETAT/coreelec-pannal.etat ; une notification ntfy dediee (priorite 3) par nouvelle release, envoyee une seule fois (bilan ou alerte quotidienne). Test : MEDIA_BILAN_GITHUB.
set -euo pipefail
export LC_ALL=C.UTF-8 PATH=/usr/sbin:/usr/bin:/sbin:/bin:/usr/local/bin

PILE=/srv/media-stack
APPS_ENV=$PILE/secrets/apps.env
MEDIA_ENV=$PILE/secrets/media.env
ETAT=${MEDIA_BILAN_ETAT:-/var/lib/media-bilan}
NTFY=${MEDIA_BILAN_NTFY:-http://127.0.0.1:2586}
POOL=/srv/media/library
TRIDENT=/srv/media/trident
BOX=${MEDIA_BILAN_BOX:-}                   # vide : COREELEC_HOST de secrets/media.env (lu plus bas, une seule source)
SEUIL_ADEBRID_J=7          # alerte si AllDebrid expire dans <= 7 jours
SEUIL_POOL_PCT=10          # alerte si espace libre du pool < 10 %
SEUIL_TRIDENT_GO=400       # alerte si espace libre du Trident < 400 Go (avant : 50, sous tous les arrêts des tâches)
# socle-20261224 (constat 5) : seuils lus dans config/seuils-espace.json (scripts/seuils_espace.py) ; valeurs ci-dessus si illisible
while IFS== read -r _k _v; do
  case $_k in trident_alerte_go) SEUIL_TRIDENT_GO=${_v%%.*} ;; pool_alerte_libre_pct) SEUIL_POOL_PCT=${_v%%.*} ;; esac
done < <(/usr/bin/python3 -I "$PILE/scripts/seuils_espace.py" 2>/dev/null || true)
unset _k _v
SEUIL_SAUV_H=48            # alerte si derniere sauvegarde de config > 48 h
SEUIL_BOX_H=24             # alerte si box injoignable depuis > 24 h
BOX_CPL=${MEDIA_BILAN_BOX_CPL:-}           # IP de secours de la box (Ethernet/CPL) : vide = COREELEC_HOST_SECOURS de media.env, sinon aucun secours
                                          # (les identifiants web de Kodi partent en clair : jamais vers une adresse non configuree)
SEUIL_CPL_H=24             # alerte si la box reste sur le CPL (Wi-Fi absent) depuis > 24 h
SEUIL_TEMP_PROB=70         # sante box : temperature SoC (C) : probleme au bilan > 70, alerte >= 80
SEUIL_TEMP_ALERTE=80
SEUIL_STORAGE_MO=2048      # sante box : alerte si /storage a moins de 2 Go libres
SEUIL_CRASH_PROB=3         # sante box : plantages Kodi sur 7 j : probleme au bilan >= 3, alerte >= 6
SEUIL_CRASH_ALERTE=6
SEUIL_RSS_KODI_MO=1800     # sante box (V3-09, B3-32) : memoire residente de kodi.bin : probleme au bilan au-dela de 1800 Mo
SEUIL_SAUV_BOX_H=216       # alerte si derniere sauvegarde de la box > 9 jours
SEUIL_PRIVE_H=216          # alerte si derniere sauvegarde privee chiffree (SSD LUKS, hebdo) > 9 jours
SEUIL_VERIF_J=45           # alerte si derniere verification complete (sha256 integral, mensuelle) > 45 jours
DEST_SAUV=("$POOL/.sauvegardes-config" /var/lib/media-sauvegardes)

# --- liste FIXE des dossiers « avant » supprimes au-dela de 30 jours (anciens secrets). Rien d'autre, jamais /var/lib/autre-service ni la box. ---
NETT_RACINE=/srv/media-stack/sauvegardes
NETT_MOTIFS=('rotation-*' 'identifiants-parent-*')
NETT_JOURS=30

usage() { sed -n '2,9p' "$0" >&2; exit 2; }
MODE=${1:-}; OPT=${2:-}
case "$MODE" in
  --simuler|--appliquer|--test-alerte) ;;
  --alertes) [[ -z $OPT || $OPT == --simuler ]] || usage ;;
  --nettoyer) [[ $OPT == --simuler || $OPT == --appliquer ]] || usage ;;
  *) usage ;;
esac

mkdir -p "$ETAT"; chmod 700 "$ETAT"
exec 9>"$ETAT/.verrou"; flock -n 9 || { echo "autre instance en cours" >&2; exit 0; }

NOW=$(date +%s)
getv() { [[ -r $1 ]] && grep -m1 -E "^$2=" "$1" | cut -d= -f2- | tr -d '\r"' | sed "s/^'//;s/'$//" || true; }
[[ -n $BOX ]] || BOX=$(getv "$MEDIA_ENV" COREELEC_HOST)              # adresse de la box : une seule source
[[ -n $BOX_CPL ]] || BOX_CPL=$(getv "$MEDIA_ENV" COREELEC_HOST_SECOURS)   # facultatif, vide par defaut
RADARR_KEY=$(getv "$APPS_ENV" RADARR_API_KEY);   SONARR_KEY=$(getv "$APPS_ENV" SONARR_API_KEY)
PROWLARR_KEY=$(getv "$APPS_ENV" PROWLARR_API_KEY); BAZARR_KEY=$(getv "$APPS_ENV" BAZARR_API_KEY)
DECY_TOKEN=$(getv "$APPS_ENV" DECYPHARR_TOKEN)
NTFY_USER=$(getv "$APPS_ENV" NTFY_USER); NTFY_PASSWORD=$(getv "$APPS_ENV" NTFY_PASSWORD)
NTFY_TOKEN=$(getv "$APPS_ENV" NTFY_TOKEN); NTFY_TOPIC=$(getv "$APPS_ENV" NTFY_TOPIC); NTFY_TOPIC=${NTFY_TOPIC:-media}
KODI_USER=$(getv "$APPS_ENV" KODI_WEB_USER); KODI_PASS=$(getv "$APPS_ENV" KODI_WEB_PASSWORD)
ADEBRID_KEY=$(getv "$MEDIA_ENV" ALLDEBRID_API_KEY)
SECRETS=("$RADARR_KEY" "$SONARR_KEY" "$PROWLARR_KEY" "$BAZARR_KEY" "$DECY_TOKEN" "$NTFY_TOKEN" "$ADEBRID_KEY")

masquer() { local t=$1 s; for s in "${SECRETS[@]}"; do [[ ${#s} -ge 12 ]] && t=${t//"$s"/***}; done; printf '%s' "$t"; }

# GET JSON avec en-tete d'authentification transmis par stdin (jamais dans la ligne de commande). api <port> <chemin> <entete> <valeur>
api() { printf 'header = "%s: %s"\n' "$3" "$4" | curl -s -m 25 -K - "http://127.0.0.1:$1$2" 2>/dev/null || true; }
code() { printf 'header = "%s: %s"\n' "$3" "$4" | curl -s -m 10 -K - -o /dev/null -w '%{http_code}' "http://127.0.0.1:$1$2" 2>/dev/null || echo 000; }
jqs() { jq -r "$1" 2>/dev/null || true; }

LIGNES=(); PROBLEMES=(); ALERTES=()
ligne() { LIGNES+=("$*"); }
prob() { PROBLEMES+=("$*"); }
alerte() { ALERTES+=("$*"); PROBLEMES+=("$*"); }
h() { numfmt --to=iec --suffix=o "$1" 2>/dev/null || echo "$1 o"; }
COMPLET=1; [[ $MODE == --alertes ]] && COMPLET=0

# ------------------------------------------------------------------ conteneurs
check_conteneurs() {
  local n=0 bad=() l nom etat st
  while IFS='|' read -r nom etat st; do
    [[ -n $nom ]] || continue; n=$((n+1))
    if [[ $etat != running || $st == *unhealthy* || $st == *Restarting* ]]; then bad+=("${nom#media-} ($etat, $st)"); fi
  done < <(docker ps -a --filter label=com.docker.compose.project=media --format '{{.Names}}|{{.State}}|{{.Status}}' 2>/dev/null || true)
  if (( n == 0 )); then ligne "Conteneurs : AUCUN conteneur media trouve"; alerte "Aucun conteneur media (pile arretee ?)"
  elif ((${#bad[@]})); then ligne "Conteneurs : $((n-${#bad[@]}))/$n sains, NON SAINS : ${bad[*]}"; alerte "Conteneur(s) non sain(s) : ${bad[*]}"
  else ligne "Conteneurs : $n/$n sains"; fi
}

# ------------------------------------------------------------------ applis
check_apps() {
  local nom port path hd key n msgs c
  for nom in Radarr:7878:/api/v3/health:RADARR_KEY Sonarr:8989:/api/v3/health:SONARR_KEY Prowlarr:9696:/api/v1/health:PROWLARR_KEY; do
    IFS=: read -r nom port path key <<<"$nom"
    local rep; rep=$(api "$port" "$path" X-Api-Key "${!key}")
    if ! jq -e 'type=="array"' >/dev/null 2>&1 <<<"$rep"; then ligne "$nom : INJOIGNABLE (API sante sans reponse)"; prob "$nom injoignable"; continue; fi
    n=$(jqs 'length' <<<"$rep")
    if [[ $n == 0 ]]; then ligne "$nom : OK"; else
      msgs=$(jq -r '[.[]|select(.type!="ok")|(.source|tostring|sub("Check$";""))+": "+(.message|.[0:70])]|join(" ; ")' <<<"$rep" 2>/dev/null || true)
      ligne "$nom : $n avertissement(s) de sante : $msgs"; prob "$nom : $n avertissement(s) de sante"
    fi
  done
  local rep; rep=$(api 6767 /api/system/health X-API-KEY "$BAZARR_KEY")
  if ! jq -e '.data|type=="array"' >/dev/null 2>&1 <<<"$rep"; then ligne "Bazarr : INJOIGNABLE"; prob "Bazarr injoignable"
  else n=$(jqs '.data|length' <<<"$rep"); if [[ $n == 0 ]]; then ligne "Bazarr : OK"; else ligne "Bazarr : $n avertissement(s) de sante"; prob "Bazarr : $n avertissement(s)"; fi; fi
  c=$(code 8282 /api/config Authorization "Bearer $DECY_TOKEN")
  if [[ $c == 200 ]] && grep -q ' /srv/media/debrid/alldebrid ' /proc/self/mountinfo; then ligne "Decypharr : OK (API 200, montage AllDebrid present)"
  elif [[ $c == 200 ]]; then ligne "Decypharr : API OK mais MONTAGE ALLDEBRID ABSENT"; prob "Decypharr : montage AllDebrid absent"
  else ligne "Decypharr : API en erreur (HTTP $c)"; prob "Decypharr : API HTTP $c"; fi
  if (exec 3<>/dev/tcp/10.0.0.10/445) 2>/dev/null; then ligne "Samba : OK (445 en ecoute)"; else ligne "Samba : 445 INJOIGNABLE"; prob "Samba injoignable"; fi
  c=$(curl -s -m 10 -o /dev/null -w '%{http_code}' "$NTFY/v1/health" || echo 000)
  [[ $c == 200 ]] && ligne "ntfy : OK" || { ligne "ntfy : HTTP $c"; prob "ntfy HTTP $c"; }
  c=$(curl -s -m 10 -o /dev/null -w '%{http_code}' http://127.0.0.1:3010/ || echo 000)
  [[ $c == 200 ]] && ligne "Homepage : OK" || { ligne "Homepage : HTTP $c"; prob "Homepage HTTP $c"; }
}

# ------------------------------------------------------------------ espace disque
check_espace() {
  local sz av pct
  read -r sz av < <(df -B1 --output=size,avail "$POOL" 2>/dev/null | tail -1 || echo "0 0")
  if [[ ${sz:-0} -gt 0 ]] && mountpoint -q "$POOL"; then
    pct=$((av*100/sz))
    ligne "Pool $POOL : $(h "$av") libres ($pct %)"
    (( pct < SEUIL_POOL_PCT )) && alerte "Pool presque plein : $pct % libres ($(h "$av"))"
  else ligne "Pool $POOL : NON MONTE"; alerte "Pool de disques non monte"; fi
  if mountpoint -q "$TRIDENT"; then
    read -r sz av < <(df -B1 --output=size,avail "$TRIDENT" | tail -1)
    ligne "Trident : $(h "$av") libres sur $(h "$sz")"
    (( av < SEUIL_TRIDENT_GO*1000*1000*1000 )) && alerte "Disque Trident : $(h "$av") libres (< $SEUIL_TRIDENT_GO Go)"
  else ligne "Trident : non monte (ignore)"; fi
  read -r sz av < <(df -B1 --output=size,avail / | tail -1); pct=$((av*100/sz))
  ligne "NVMe systeme / : $(h "$av") libres ($pct %)"
  (( pct < SEUIL_POOL_PCT )) && prob "NVMe systeme : $pct % libres"
  return 0
}

smart_un() { # smart_un <peripherique> -> imprime PASSED | FAILED | ILLISIBLE
  local out; out=$(smartctl -H "$1" 2>&1 || true)
  if grep -q 'Please specify device type' <<<"$out"; then out=$(smartctl -H -d sat "$1" 2>&1 || true); fi
  if grep -Eq 'overall-health.*: *PASSED|SMART Health Status: *OK' <<<"$out"; then echo PASSED
  elif grep -Eq 'overall-health.*: *FAILED|SMART Health Status: *(FAIL|.*impending)' <<<"$out"; then echo FAILED
  else echo ILLISIBLE; fi
}
check_smart() {
  local src d dev res lst=() seen=" " r=()
  while read -r src; do [[ $src == /dev/* ]] && lst+=("$src"); done < <(findmnt -rn -o SOURCE,TARGET | awk '$2 ~ /^\/mnt\/media\//{print $1}')
  mountpoint -q "$TRIDENT" && lst+=("$(findmnt -no SOURCE "$TRIDENT")")
  for src in "${lst[@]}"; do
    d=$(lsblk -no pkname "$src" 2>/dev/null | head -1); dev=/dev/${d:-${src#/dev/}}
    [[ $seen == *" $dev "* ]] && continue; seen+="$dev "
    res=$(smart_un "$dev"); r+=("${dev#/dev/}=$res")
    [[ $res == FAILED ]] && alerte "SMART non PASSED sur $dev ($res)"
    [[ $res == ILLISIBLE ]] && prob "SMART illisible sur $dev"
  done
  ((${#r[@]})) && ligne "SMART (-H) : ${r[*]}" || ligne "SMART : aucun disque du pool/Trident detecte"
}

# ------------------------------------------------------------------ tests de disques longs (chantier RETRAIT-SDE, 13/12/2026)
# Lit /var/lib/media-bilan/test-sde.etat et test-sdc.etat ecrits par scripts/retrait-sde/tests-disques.sh (unites media-test-sde / media-test-sdc).
# Alerte : test interrompu (unite arretee avant la fin), verdict A_REMPLACER (sde) ou A_SURVEILLER (sdc) pendant 14 jours apres la fin. Rien si aucun fichier d'etat.
check_tests_disques() {
  local t f ph vd db fin det u last age
  for t in sde sdc; do
    f=$ETAT/test-$t.etat; [[ -r $f ]] || continue
    ph=$(getv "$f" phase); vd=$(getv "$f" verdict); db=$(getv "$f" debut); fin=$(getv "$f" fin); det=$(getv "$f" detail)
    u=$(systemctl is-active "media-test-$t.service" 2>/dev/null || true)
    if [[ $vd == en_cours ]]; then
      last=$(tail -n 1 "$PILE/plan/$([[ $t == sde ]] && echo test-sde-badblocks || echo test-sdc-lecture).log" 2>/dev/null | cut -c1-120 || true)
      if [[ $u == active || $u == activating ]]; then
        ligne "Test disque $t : EN COURS (phase $ph, depuis $(( (NOW-${db:-$NOW})/3600 )) h) ; derniere ligne : ${last:-n/a}"
      else prob "Test disque $t INTERROMPU (phase $ph, unite media-test-$t : $u)"; alerte "Test disque $t interrompu en phase $ph (journalctl -u media-test-$t)"; ligne "Test disque $t : INTERROMPU (phase $ph)"; fi
    else
      age=$(( (NOW-${fin:-$NOW})/86400 ))
      ligne "Test disque $t : TERMINE, verdict $vd ($det), il y a $age j"
      if [[ $vd == A_REMPLACER || $vd == A_SURVEILLER ]] && (( age <= 14 )); then alerte "Test disque $t : verdict $vd ($det) ; voir plan/RETRAIT-SDE.md"; fi
    fi
  done
  return 0
}

# ------------------------------------------------------------------ corbeille Radarr (ajout revue 18/12/2026)
# Les remplacements de films (pilote VF, qualite-audit, ameliorer) mettent l'ancien fichier dans la corbeille Radarr, que Radarr vide
# seul apres recycleBinCleanupDays jours (date de modification = date de mise en corbeille). Alerte 3 jours avant la purge des plus anciens.
check_corbeille_radarr() {
  local c=$POOL/.corbeille/radarr j d n vieux reste
  [[ -d $c ]] || return 0
  j=$(api 7878 /api/v3/config/mediamanagement X-Api-Key "$RADARR_KEY")
  d=$(printf '%s' "$j" | python3 -I -c 'import json,sys; print(json.load(sys.stdin).get("recycleBinCleanupDays",""))' 2>/dev/null || true)
  n=$(find "$c" -type f -size +1M 2>/dev/null | wc -l || true)
  [[ $d =~ ^[0-9]+$ ]] || { ligne "Corbeille Radarr : $n fichier(s) de plus de 1 Mo, reglage de purge illisible"; return 0; }
  (( n > 0 )) || { ligne "Corbeille Radarr : vide (purge a $d j)"; return 0; }
  if (( d == 0 )); then ligne "Corbeille Radarr : $n fichier(s) de plus de 1 Mo, purge automatique desactivee"; return 0; fi
  vieux=$(find "$c" -type f -size +1M -printf '%T@\n' 2>/dev/null | sort -n | head -n 1 | cut -d. -f1 || true)
  [[ $vieux =~ ^[0-9]+$ ]] || return 0
  reste=$(( (vieux + d*86400 - NOW) / 86400 ))
  ligne "Corbeille Radarr : $n fichier(s) de plus de 1 Mo, purge automatique a $d j, premiers supprimes dans $reste j"
  if (( reste <= 3 )); then alerte "Corbeille Radarr : purge des anciens fichiers remplaces dans $reste j ($n fichier(s) de plus de 1 Mo, $c) ; garder ? voir plan/trident/REMPLACEMENT-VF.md"; fi
  return 0
}

# ------------------------------------------------------------------ AllDebrid
check_alldebrid() {
  local rep prem until j
  [[ -n $ADEBRID_KEY ]] || { ligne "AllDebrid : cle absente de media.env"; prob "AllDebrid : cle absente"; return 0; }
  rep=$(printf 'header = "Authorization: Bearer %s"\n' "$ADEBRID_KEY" | curl -s -m 20 -K - https://api.alldebrid.com/v4/user 2>/dev/null || true)
  if [[ $(jqs '.status' <<<"$rep") != success ]]; then ligne "AllDebrid : API sans reponse exploitable ($(jqs '.error.code // "reseau"' <<<"$rep"))"; prob "AllDebrid : API injoignable"; return 0; fi
  prem=$(jqs '.data.user.isPremium' <<<"$rep"); until=$(jqs '.data.user.premiumUntil // 0' <<<"$rep")
  j=$(( (until-NOW)/86400 ))
  if [[ $prem != true ]]; then ligne "AllDebrid : premium INACTIF"; alerte "AllDebrid : premium inactif (expire)"
  else
    ligne "AllDebrid : premium jusqu'au $(date -d "@$until" +%d/%m/%Y) ($j j restants)"
    (( j <= SEUIL_ADEBRID_J )) && alerte "AllDebrid expire dans $j j ($(date -d "@$until" +%d/%m/%Y))"
  fi
  return 0
}

# ------------------------------------------------------------------ liens AllDebrid (lecture seule ; chemins conteneur /mnt/debrid -> /srv/media/debrid ; ajout revue 18/12/2026)
check_liens_debrid() {
  local out rc=0
  out=$(timeout 120 python3 -I "$(dirname "$0")/controle-liens-debrid.py" 2>&1) || rc=$?
  out=$(printf '%s' "$out" | head -1)
  case $rc in
    0) ligne "Liens AllDebrid : $out" ;;
    1) ligne "Liens AllDebrid : $out"; prob "Liens AllDebrid casses : $out" ;;
    *) ligne "Liens AllDebrid : controle impossible ($out)"; prob "Liens AllDebrid : controle impossible" ;;
  esac
  return 0
}

# ------------------------------------------------------------------ Prowlarr, files, comptages
check_indexeurs() {
  local idx st r
  idx=$(api 9696 /api/v1/indexer X-Api-Key "$PROWLARR_KEY"); st=$(api 9696 /api/v1/indexerstatus X-Api-Key "$PROWLARR_KEY")
  if ! jq -e 'type=="array"' >/dev/null 2>&1 <<<"$idx"; then ligne "Indexeurs : API Prowlarr sans reponse"; return 0; fi
  [[ -n $st ]] || st='[]'
  r=$(jq -rn --argjson i "$idx" --argjson s "$st" --arg now "$(date -u +%Y-%m-%dT%H:%M:%SZ)" '
     ([$i[]|select(.enable==false)|.name]) as $off
     | ([$s[]|select(.disabledTill!=null and .disabledTill>$now)|.indexerId as $id|($i[]|select(.id==$id)|.name)]) as $fail
     | "\($i|length) indexeurs ; desactives par l utilisateur : \(if ($off|length)==0 then "aucun" else ($off|join(", ")) end) ; mis en echec par Prowlarr : \(if ($fail|length)==0 then "aucun" else ($fail|join(", ")) end)|\(($off|length)+($fail|length))"' 2>/dev/null || true)
  [[ -n $r ]] || { ligne "Indexeurs : lecture impossible"; return 0; }
  ligne "Indexeurs : ${r%|*}"; [[ ${r##*|} != 0 ]] && prob "Indexeur(s) en echec/desactive(s) : ${r%|*}" || true
}
check_files() {
  local nom port key rep tot bad titres out=()
  for nom in Radarr:7878:RADARR_KEY Sonarr:8989:SONARR_KEY; do
    IFS=: read -r nom port key <<<"$nom"
    rep=$(api "$port" '/api/v3/queue?pageSize=200' X-Api-Key "${!key}")
    jq -e '.records' >/dev/null 2>&1 <<<"$rep" || { out+=("$nom : file illisible"); continue; }
    tot=$(jqs '.totalRecords' <<<"$rep")
    bad=$(jqs '[.records[]|select(.status=="failed" or .status=="warning" or .trackedDownloadStatus=="warning" or .trackedDownloadStatus=="error" or .trackedDownloadState=="importBlocked" or .trackedDownloadState=="failedPending" or .trackedDownloadState=="failed")]|length' <<<"$rep")
    if [[ ${bad:-0} -gt 0 ]]; then
      titres=$(jqs '[.records[]|select(.status=="failed" or .status=="warning" or .trackedDownloadStatus=="warning" or .trackedDownloadStatus=="error" or .trackedDownloadState=="importBlocked" or .trackedDownloadState=="failedPending" or .trackedDownloadState=="failed")|(.title|tostring|.[0:50])]|.[0:3]|join(" / ")' <<<"$rep")
      out+=("$nom $tot en file dont $bad en echec/bloques ($titres)"); prob "$nom : $bad telechargement(s) en echec/bloque(s)"
    else out+=("$nom $tot en file, aucun en echec"); fi
  done
  local joint=; for n in "${out[@]}"; do joint+="${joint:+ ; }$n"; done; ligne "Files : $joint"
}
check_comptes() {
  local d7 m s mf ms ep ia ie
  d7=$(date -u -d '-7 days' +%Y-%m-%dT%H:%M:%SZ)
  m=$(api 7878 /api/v3/movie X-Api-Key "$RADARR_KEY"); s=$(api 8989 /api/v3/series X-Api-Key "$SONARR_KEY")
  if jq -e 'type=="array"' >/dev/null 2>&1 <<<"$m"; then
    mf=$(jq -r --arg d "$d7" '"\(length) films (\([.[]|select(.hasFile)]|length) avec fichier), \([.[]|select(.added>$d)]|length) ajoutes sur 7 j"' <<<"$m")
  else mf="Radarr illisible"; fi
  if jq -e 'type=="array"' >/dev/null 2>&1 <<<"$s"; then
    ep=$(api 8989 "/api/v3/history/since?date=$d7&eventType=downloadFolderImported" X-Api-Key "$SONARR_KEY" | jqs 'length')
    ms=$(jq -r --arg d "$d7" '"\(length) series, \([.[].statistics.episodeFileCount // 0]|add // 0) episodes, \([.[]|select(.added>$d)]|length) series ajoutees sur 7 j"' <<<"$s")
    ms="$ms, ${ep:-?} import(s) d'episodes sur 7 j"
  else ms="Sonarr illisible"; fi
  ligne "Bibliotheque : $mf ; $ms"
}

# ------------------------------------------------------------------ sauvegarde de config
check_sauvegarde() {
  local d a best= bm=0 m age_h v rc txt
  for d in "${DEST_SAUV[@]}"; do
    a=$(ls -1 "$d"/media-config-*.tar.zst "$d"/media-config-*.tar.zst.gpg 2>/dev/null | sort -t- -k3,3 -k4,4 | tail -1 || true)
    [[ -n $a ]] || continue
    m=$(stat -c %Y "$a"); (( m > bm )) && { bm=$m; best=$a; }
  done
  if [[ -z $best ]]; then ligne "Sauvegarde config : AUCUNE archive trouvee"; alerte "Sauvegarde de config : aucune archive"; return 0; fi
  age_h=$(( (NOW-bm)/3600 ))
  txt="derniere il y a $age_h h ($(basename "$best" | sed -E 's/media-config-([0-9]{4})([0-9]{2})([0-9]{2})-([0-9]{2})([0-9]{2}).*/\3\/\2 \4:\5/'))"
  if (( COMPLET )); then
    if v=$("$PILE/scripts/sauvegarder-configs.sh" --verifier "$best" 2>&1); then txt+=", verification OK ($(grep -o 'bases SQLite controlees : [0-9]*\|bases SQLite contrôlées : [0-9]*' <<<"$v" | grep -o '[0-9]*$') bases)"
    else txt+=", VERIFICATION EN ECHEC"; prob "Sauvegarde de config : verification en echec"; fi
    systemctl is-failed --quiet media-sauvegarde.service && { txt+=" ; media-sauvegarde.service en ECHEC"; prob "media-sauvegarde.service en echec"; } || true
  fi
  ligne "Sauvegarde config : $txt"
  (( age_h > SEUIL_SAUV_H )) && alerte "Derniere sauvegarde de config il y a $age_h h (> $SEUIL_SAUV_H h)"
  return 0
}

# ------------------------------------------------------------------ sauvegarde privee chiffree (sauvegarde-privee.sh, timer hebdo)
check_sauvegarde_privee() { # actif seulement si le timer est installe ; lit l'etat ecrit par le script (aucun nom de fichier)
  [[ -e /etc/systemd/system/prive-sauvegarde.timer ]] || return 0
  local f=/var/lib/prive-sauvegarde/derniere-reussite t age_h
  if [[ ! -r $f ]]; then ligne "Sauvegarde privee : AUCUNE reussite enregistree"; alerte "Sauvegarde privee chiffree : aucune reussite enregistree"; return 0; fi
  t=$(cat "$f"); age_h=$(( (NOW-t)/3600 ))
  ligne "Sauvegarde privee : derniere reussie il y a $age_h h ($(date -d "@$t" '+%d/%m %H:%M'))"
  (( age_h > SEUIL_PRIVE_H )) && alerte "Derniere sauvegarde privee chiffree il y a $age_h h (> $SEUIL_PRIVE_H h)"
  # revue 18/12/2026 : un echec PLUS ANCIEN que la derniere reussite (ex. essai du 13/12 15:01 puis reussite a 17:14) n'est qu'une information
  if systemctl is-failed --quiet prive-sauvegarde.service; then
    local tf; tf=$(systemctl show --timestamp=unix -p ExecMainExitTimestamp --value prive-sauvegarde.service 2>/dev/null); tf=${tf#@}
    if [[ $tf =~ ^[0-9]+$ ]] && (( t > tf )); then
      ligne "Sauvegarde privee : unite en etat failed depuis un ancien echec ($(date -d "@$tf" '+%d/%m %H:%M')), couvert par la reussite suivante (systemctl reset-failed prive-sauvegarde.service)"
    else prob "prive-sauvegarde.service en echec"; fi
  fi
  # verification complete mensuelle (sha256 integral) : lit l'horodatage ecrit par `sauvegarde-privee.sh verifier-complet`
  if [[ -e /etc/systemd/system/prive-verif-complete.timer ]]; then
    local fv=/var/lib/prive-sauvegarde/derniere-verif-complete tv age_j
    if [[ -r $fv ]]; then
      tv=$(cat "$fv"); age_j=$(( (NOW-tv)/86400 ))
      ligne "Verification complete (sha256) : derniere reussie il y a $age_j j"
      (( age_j > SEUIL_VERIF_J )) && alerte "Verification complete de la sauvegarde privee : derniere reussite il y a $age_j j (> $SEUIL_VERIF_J j)"
    else ligne "Verification complete (sha256) : aucune reussite enregistree"; fi
    systemctl is-failed --quiet prive-verif-complete.service && prob "prive-verif-complete.service en echec" || true
  fi
  return 0
}

# ------------------------------------------------------------------ veille CoreELEC pannal (p3i), API GitHub publique sans jeton
# Releases de github.com/pannal/CoreELEC (+ tickets #159 ecran vert P7 FEL, #154 flash magenta, #161 plantage PGS, dans le bilan complet seulement).
# Etat : $ETAT/coreelec-pannal.etat (600) : releases_vues=<tags separes par des virgules>, derniere_ok=<epoch>, ticket_<n>=open|closed.
# Nouvelle release (tag absent de releases_vues) => UNE notification ntfy dediee (priorite 3), envoyee par le premier passage qui la voit
#   (alerte quotidienne 09:00 ou bilan du dimanche), puis memorisee : jamais repetee. 1er passage : etat initial enregistre sans notification,
#   sauf si la derniere release est deja « T5a ou plus recente ». Reseau absent / limite de requetes atteinte : simple ligne d'information.
# --simuler : rien n'est ecrit ni envoye. Variable de test : MEDIA_BILAN_GITHUB (URL de base, defaut https://api.github.com).
GH=${MEDIA_BILAN_GITHUB:-https://api.github.com}
GH_DEPOT=pannal/CoreELEC
GH_TICKETS=("159:ecran vert P7 FEL" "154:flash magenta" "161:plantage PGS")
GH_SEUIL_SANS_REPONSE_J=21 # prob si aucun controle reussi depuis 21 jours
INFOS=(); NOUV_TICKETS=()   # INFOS : a joindre a l'alerte quotidienne si elle part de toute facon

gh_get() { # gh_get <chemin> <fichier-corps> <fichier-entetes> -> imprime le code HTTP (000 = pas de reseau)
  local c; c=$(curl -s -m 20 -H 'Accept: application/vnd.github+json' -H 'User-Agent: media-bilan' -D "$3" -o "$2" -w '%{http_code}' "$GH$1" 2>/dev/null || true)
  [[ $c =~ ^[0-9]{3}$ ]] && echo "$c" || echo 000
}
tag_t5a_ou_plus() { # tag_t5a_ou_plus <tag> : vrai si T5a ou plus recent (T5<lettre>, T6, T10...) ; faux pour T5, T4c...
  [[ $1 =~ ^[Tt]([0-9]+)([a-z]*) ]] || return 1
  local n=${BASH_REMATCH[1]} s=${BASH_REMATCH[2]}
  (( 10#$n > 5 )) || { (( 10#$n == 5 )) && [[ -n $s ]]; }
}
propre() { printf '%s' "$1" | tr -d '\000-\037\177' | cut -c1-"${2:-80}"; } # texte externe : sans controle, tronque

check_veille_coreelec() {
  local etat=$ETAT/coreelec-pannal.etat hd cr rc rem reset rel tags vues="" nouvelles=() t nom date lien last prem=0 i
  hd=$(mktemp "$ETAT/.gh.XXXXXX"); cr=$(mktemp "$ETAT/.gh.XXXXXX")
  rc=$(gh_get "/repos/$GH_DEPOT/releases?per_page=15" "$cr" "$hd")
  if [[ $rc != 200 ]]; then
    rem=$(grep -i '^x-ratelimit-remaining:' "$hd" 2>/dev/null | tr -d '\r' | awk '{print $2}' | head -1 || true)
    reset=$(grep -i '^x-ratelimit-reset:' "$hd" 2>/dev/null | tr -d '\r' | awk '{print $2}' | head -1 || true)
    if [[ $rc == 000 ]]; then ligne "CoreELEC pannal : API GitHub injoignable (pas de reseau ?), controle ignore"
    elif [[ $rc == 403 || $rc == 429 ]] && [[ ${rem:-} == 0 || $rc == 429 ]]; then
      ligne "CoreELEC pannal : limite de requetes GitHub atteinte (reprise vers $( [[ ${reset:-} =~ ^[0-9]+$ ]] && date -d "@$reset" +%H:%M || echo '?' )), controle ignore"
    else ligne "CoreELEC pannal : API GitHub en erreur (HTTP $rc), controle ignore"; fi
    last=$(getv "$etat" derniere_ok)
    if [[ ${last:-} =~ ^[0-9]+$ ]] && (( (NOW-last)/86400 > GH_SEUIL_SANS_REPONSE_J )); then prob "Veille CoreELEC pannal : aucun controle reussi depuis $(( (NOW-last)/86400 )) j"; fi
    rm -f "$hd" "$cr"; return 0
  fi
  rel=$(jq -c '[.[]|select(.draft==false and (.tag_name|test("^[A-Za-z0-9._-]{1,40}$")))]|sort_by(.published_at)' "$cr" 2>/dev/null || true)
  rm -f "$hd" "$cr"
  if ! jq -e 'type=="array" and length>0' >/dev/null 2>&1 <<<"$rel"; then ligne "CoreELEC pannal : reponse GitHub illisible ou sans release, controle ignore"; return 0; fi
  tags=$(jq -r '.[].tag_name' <<<"$rel")
  last=$(jq -r '.[-1]|"\(.tag_name)|\(.published_at)|\(.prerelease)"' <<<"$rel")
  IFS='|' read -r t date prem <<<"$last"; [[ $prem == true ]] && prem=" (pre-release)" || prem=""
  [[ -f $etat ]] && vues=$(getv "$etat" releases_vues) || true
  # releases nouvelles = tags non memorises ; 1er passage : tout est « vu », sauf si la derniere est deja T5a ou plus
  if [[ -z $vues ]]; then
    tag_t5a_ou_plus "$t" && nouvelles+=("$t")
  else
    while read -r i; do [[ ,$vues, == *,"$i",* ]] || nouvelles+=("$i"); done <<<"$tags"
  fi
  ligne "CoreELEC pannal : derniere release $(propre "$t" 40)$prem du $(date -d "$date" +%d/%m/%Y 2>/dev/null || echo '?') ; releases connues : $(wc -l <<<"$tags")"
  [[ -z $vues ]] && ligne "CoreELEC pannal : premier passage, etat initial a enregistrer (aucune notification sauf T5a ou plus recent)"
  if tag_t5a_ou_plus "$t"; then ligne "CoreELEC pannal : T5a OU PLUS RECENT DISPONIBLE ($(propre "$t" 40)) : voir plan/am6b/COREELEC-PANNAL-T5.md (conditions de passage)"; fi

  # tickets (bilan complet seulement)
  local tk=() n lib ts prev chg corps tkstr=""
  if (( COMPLET )); then
    for i in "${GH_TICKETS[@]}"; do
      n=${i%%:*}; lib=${i#*:}
      cr=$(mktemp "$ETAT/.gh.XXXXXX"); hd=$(mktemp "$ETAT/.gh.XXXXXX")
      rc=$(gh_get "/repos/$GH_DEPOT/issues/$n" "$cr" "$hd")
      if [[ $rc == 200 ]]; then ts=$(jq -r '.state // empty' "$cr" 2>/dev/null || true); else ts=; fi
      rm -f "$cr" "$hd"
      [[ $ts == open || $ts == closed ]] || { tk+=("#$n ($lib) : etat inconnu"); continue; }
      prev=$(getv "$etat" "ticket_$n")
      if [[ -n $prev && $prev != "$ts" ]]; then chg=" [CHANGE : etait $prev]"; else chg=""; fi
      tk+=("#$n ($lib) $([[ $ts == open ]] && echo ouvert || echo FERME)$chg"); NOUV_TICKETS+=("ticket_$n=$ts")
    done
    tkstr=$(printf '%s ; ' "${tk[@]}"); tkstr=${tkstr% ; }
    ligne "CoreELEC pannal, tickets : $tkstr"
  fi

  # notification dediee, une seule fois par release (memorisee seulement si l'envoi a reussi)
  local ok=1
  if ((${#nouvelles[@]})); then
    for i in "${nouvelles[@]}"; do
      nom=$(jq -r --arg t "$i" '[.[]|select(.tag_name==$t)][0]|(.name // .tag_name)' <<<"$rel"); nom=$(propre "$nom" 80)
      date=$(jq -r --arg t "$i" '[.[]|select(.tag_name==$t)][0].published_at' <<<"$rel")
      lien="https://github.com/$GH_DEPOT/releases/tag/$i"
      corps="Nouvelle release de pannal/CoreELEC : $nom (tag $i), publiee le $(date -d "$date" '+%d/%m/%Y' 2>/dev/null || echo '?')."$'\n'"Lien : $lien"
      tag_t5a_ou_plus "$i" && corps+=$'\n'"C'est T5a ou plus recent : le correctif du ticket #159 (ecran vert P7 FEL) est peut-etre inclus. Voir plan/am6b/COREELEC-PANNAL-T5.md pour les conditions de passage (rien n'est installe automatiquement)."
      [[ -n $tkstr ]] && corps+=$'\n'"Tickets : $tkstr" || true
      INFOS+=("Nouvelle release CoreELEC pannal : $nom ($lien)")
      if ! sortir "CoreELEC pannal : nouvelle release $(propre "$i" 40)" 3 package "$corps"; then ok=0; fi
    done
  fi
  # memorisation (jamais en simulation) : on n'ajoute les tags nouveaux que si tout est parti
  if [[ $MODE != --simuler && $OPT != --simuler ]]; then
    local nv=$vues f; (( ok )) && nv=$(printf '%s\n' "$vues" "$tags" | tr ',' '\n' | grep -v '^$' | sort -u | paste -sd, -) || true
    [[ -z $vues && $ok == 0 ]] && nv=""
    f=$(mktemp "$ETAT/.etat.XXXXXX"); chmod 600 "$f"
    { echo "releases_vues=$nv"; echo "derniere_ok=$NOW"
      if (( COMPLET )); then printf '%s\n' "${NOUV_TICKETS[@]}"; else grep -E '^ticket_' "$etat" 2>/dev/null || true; fi; } > "$f"
    mv -f "$f" "$etat"
  fi
  return 0
}


# ------------------------------------------------------------------ veille des firmwares de la box (A-12, home-cinema-v1-20261224)
# avdvplus au-dela de R10 et CoreELEC 22 finale : scripts/veille-firmware-box.py (2 GET vers l'API publique GitHub, une fois par jour au plus,
# notification « Box : ... » une seule fois par nouveaute, rangee au bilan du matin par la politique des notifications). Rien n'est installe.
# Retour : remettre ce fichier depuis /var/lib/autre-service/sauvegardes/home-cinema-v1-20261224/scripts/bilan-media.sh
check_veille_firmware() {
  local m=--appliquer l; [[ $MODE == --simuler || $OPT == --simuler ]] && m=--simuler
  while IFS= read -r l; do [[ $l == "LIGNE "* ]] && ligne "$(propre "${l#LIGNE }" 220)"; done \
    < <(VEILLE_FIRMWARE_ETAT="$ETAT/veille-firmware.json" timeout 60 python3 -I "$PILE/scripts/veille-firmware-box.py" "$m" 2>/dev/null || true)
  return 0
}

# ------------------------------------------------------------------ copie hors site chiffree (sauvegarde-hors-site.sh, timer hebdo ; actif SEULEMENT si le timer est active)
check_hors_site() {
  local d=/var/lib/hors-site/disque-derniere-copie j # disque USB chiffre chez un proche : rotation conseillee tous les 90 j (information, pas d'alerte quotidienne)
  if [[ -r $d ]]; then j=$(( (NOW-$(cat "$d"))/86400 )); ligne "Disque hors site (proche) : derniere copie il y a $j j"; (( j > 120 )) && prob "Disque hors site chez le proche : copie vieille de $j j (rotation conseillee : 90 j)" || true; fi
  systemctl is-enabled --quiet hors-site-sauvegarde.timer 2>/dev/null || return 0
  local f=/var/lib/hors-site/derniere-reussite t age_h
  if [[ ! -r $f ]]; then ligne "Copie hors site : AUCUNE reussite enregistree"; alerte "Copie hors site chiffree : aucune reussite enregistree"; return 0; fi
  t=$(cat "$f"); age_h=$(( (NOW-t)/3600 ))
  ligne "Copie hors site : derniere reussie il y a $age_h h ($(date -d "@$t" '+%d/%m %H:%M'))"
  (( age_h > 216 )) && alerte "Derniere copie hors site chiffree il y a $age_h h (> 216 h)"
  systemctl is-failed --quiet hors-site-sauvegarde.service && prob "hors-site-sauvegarde.service en echec" || true
  return 0
}

# ------------------------------------------------------------------ box AM6B+ / Kodi (etat memorise, sante, Wi-Fi/CPL)
# Lecture seule sur la box : ping, JSON-RPC Ping/GetProperties, et UNE connexion SSH (commandes de lecture : /sys, df, find, /etc/os-release, iw).
ssh_box() { # ssh_box <ip> <commande> ; mot de passe par SSH_ASKPASS (fichier 600 dans /dev/shm, supprime), jamais en argument ni affiche
  local ip=$1 d rc=0
  d=$(mktemp -d /dev/shm/bilan-box.XXXXXX 2>/dev/null) || return 1
  getv "$MEDIA_ENV" COREELEC_PASSWORD | tr -d '\n' > "$d/pw"; chmod 600 "$d/pw"
  printf '#!/bin/sh\ncat %s\n' "$d/pw" > "$d/ap"; chmod 700 "$d/ap"
  SSH_ASKPASS="$d/ap" SSH_ASKPASS_REQUIRE=force ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=accept-new \
    -o "UserKnownHostsFile=$PILE/config/kodi-ssh/known_hosts" -o PubkeyAuthentication=no \
    -o PreferredAuthentications=password,keyboard-interactive -o NumberOfPasswordPrompts=1 -o LogLevel=ERROR \
    "root@$ip" "$2" </dev/null 2>/dev/null || rc=$?
  rm -rf "$d"; return $rc
}
sante_box() { # sante_box <ip> <wifi|cpl> : temperature SoC, uptime, espace /storage, plantages Kodi 7 j, version CoreELEC/Kodi
  local ip=$1 reseau=$2 out hn t_mc up_s ko_libre pct crash ce sig kv prev txt="" f rpc
  out=$(ssh_box "$ip" 'T=0; for z in /sys/class/thermal/thermal_zone*/temp; do v=$(cat "$z" 2>/dev/null); [ "${v:-0}" -gt "$T" ] && T=$v; done
echo temp_mc=$T; echo uptime_s=$(cut -d. -f1 /proc/uptime); echo libre_ko=$(df -k /storage | tail -1 | awk "{print \$4}")
echo pct=$(df -k /storage | tail -1 | awk "{print \$5}"); echo crash7=$(find /storage/.kodi/temp -maxdepth 1 -name "kodi_crashlog_*" -mtime -7 2>/dev/null | wc -l)
echo ce=$(sed -n "s/^VERSION=\"\(.*\)\"/\1/p" /etc/os-release); echo hn=$(hostname)
echo sig=$(iw dev wlan0 link 2>/dev/null | sed -n "s/^[[:space:]]*signal: //p")
echo rss_ko=$(sed -n "s/^VmRSS:[[:space:]]*\\([0-9]*\\).*/\\1/p" /proc/$(pidof kodi.bin | cut -d" " -f1)/status 2>/dev/null)' || true)
  hn=$(sed -n 's/^hn=//p' <<<"$out")
  if [[ $hn != CoreELEC ]]; then ligne "Sante box : SSH sans reponse exploitable (hote $ip, nom '${hn:-?}') : non evaluee"; return 0; fi
  t_mc=$(sed -n 's/^temp_mc=//p' <<<"$out"); up_s=$(sed -n 's/^uptime_s=//p' <<<"$out"); ko_libre=$(sed -n 's/^libre_ko=//p' <<<"$out")
  local rss_ko; rss_ko=$(sed -n 's/^rss_ko=//p' <<<"$out"); [[ $rss_ko =~ ^[0-9]+$ ]] || rss_ko=0
  pct=$(sed -n 's/^pct=//p' <<<"$out"); crash=$(sed -n 's/^crash7=//p' <<<"$out"); ce=$(sed -n 's/^ce=//p' <<<"$out"); sig=$(sed -n 's/^sig=//p' <<<"$out")
  rpc=$(printf 'user = "%s:%s"\n' "$KODI_USER" "$KODI_PASS" | curl -s -m 8 -K - -H 'Content-Type: application/json' \
    -d '{"jsonrpc":"2.0","method":"Application.GetProperties","params":{"properties":["version"]},"id":1}' "http://$ip:8080/jsonrpc" 2>/dev/null || true)
  kv=$(jq -r '.result.version | "\(.major).\(.minor)"' <<<"$rpc" 2>/dev/null || true); [[ $kv =~ ^[0-9]+\.[0-9]+$ ]] || kv="?"
  [[ $t_mc =~ ^[0-9]+$ ]] || t_mc=0; [[ $up_s =~ ^[0-9]+$ ]] || up_s=0; [[ $ko_libre =~ ^[0-9]+$ ]] || ko_libre=0; [[ $crash =~ ^[0-9]+$ ]] || crash=0
  local t_c=$(( t_mc/1000 )) libre_mo=$(( ko_libre/1024 ))
  txt="SoC ${t_c} C, allumee depuis $((up_s/86400)) j $((up_s%86400/3600)) h, /storage $(h $((ko_libre*1024))) libres (${pct:-?} utilises), plantages Kodi sur 7 j : $crash, CoreELEC ${ce:-?}, Kodi $kv, reseau : "
  if [[ $reseau == wifi ]]; then txt+="Wi-Fi${sig:+ ($sig)}"; else txt+="CPL (Ethernet)"; fi
  (( rss_ko > 0 )) && txt+=", Kodi $((rss_ko/1024)) Mo en memoire"
  (( rss_ko/1024 > SEUIL_RSS_KODI_MO )) && prob "Box AM6B+ : Kodi occupe $((rss_ko/1024)) Mo de memoire (> $SEUIL_RSS_KODI_MO Mo) : relance hors lecture conseillee" || true
  # memorisation des versions : signale un changement (mise a jour de CoreELEC ou de Kodi)
  f=$ETAT/box.versions; prev=$(getv "$f" versions)
  if [[ -n $prev && $prev != "$ce | $kv" && $kv != "?" ]]; then txt+=" [VERSION CHANGEE : etait $prev]"; INFOS+=("Box AM6B+ : version changee, etait $prev, maintenant $ce | $kv"); fi
  if [[ $MODE != --simuler && $OPT != --simuler && $kv != "?" && -n $ce ]]; then ( umask 077; echo "versions=$ce | $kv" > "$f" ); fi
  ligne "Sante box : $txt"
  if (( t_c >= SEUIL_TEMP_ALERTE )); then alerte "Box AM6B+ : SoC a ${t_c} C (seuil d'alerte $SEUIL_TEMP_ALERTE C)"
  elif (( t_c > SEUIL_TEMP_PROB )); then prob "Box AM6B+ : SoC a ${t_c} C (> $SEUIL_TEMP_PROB C)"; fi
  (( ko_libre > 0 && libre_mo < SEUIL_STORAGE_MO )) && alerte "Box AM6B+ : /storage presque plein ($libre_mo Mo libres, seuil $SEUIL_STORAGE_MO Mo)" || true
  if (( crash >= SEUIL_CRASH_ALERTE )); then alerte "Box AM6B+ : $crash plantages de Kodi en 7 jours (kodi_crashlog_* sur la box)"
  elif (( crash >= SEUIL_CRASH_PROB )); then prob "Box AM6B+ : $crash plantages de Kodi en 7 jours"; fi
  return 0
}
check_box() {
  local ko cpl up234=0 up158=0 ip="" reseau="" rpc="" ok_kodi=0 duree_h depuis txt_k
  ko=$ETAT/box.ko_depuis; cpl=$ETAT/box.cpl_depuis
  if [[ -e ${BOX_ABSENCE_INTERRUPTEUR:-$PILE/config/BOX-ABSENTE} ]]; then   # box-absence-20261224 : pause d'absence, ni ping ni JSON-RPC ni SSH
    [[ $MODE == --simuler ]] || rm -f "$ko" "$cpl"
    ligne "Box en pause d'absence depuis $(( (NOW - $(date -r "${BOX_ABSENCE_INTERRUPTEUR:-$PILE/config/BOX-ABSENTE}" +%s)) / 86400 )) jour(s) (le $(date -r "${BOX_ABSENCE_INTERRUPTEUR:-$PILE/config/BOX-ABSENTE}" '+%d/%m')) ; elle se réveillera à la première lecture (ou bouton « Je suis rentré » de la page)"
    return 0
  fi
  ping -c1 -W2 "$BOX" >/dev/null 2>&1 && up234=1 || true
  [[ -n $BOX_CPL ]] && ping -c1 -W2 "$BOX_CPL" >/dev/null 2>&1 && up158=1 || true
  if (( up234 )); then ip=$BOX; reseau=wifi; elif (( up158 )); then ip=$BOX_CPL; reseau=cpl; fi
  if [[ -n $ip ]]; then
    rpc=$(printf 'user = "%s:%s"\n' "$KODI_USER" "$KODI_PASS" | curl -s -m 8 -K - -H 'Content-Type: application/json' -d '{"jsonrpc":"2.0","method":"JSONRPC.Ping","id":1}' "http://$ip:8080/jsonrpc" 2>/dev/null || true)
    [[ $rpc == *pong* ]] && ok_kodi=1
    [[ $MODE == --simuler ]] || rm -f "$ko"
    if [[ $reseau == wifi ]]; then
      [[ $MODE == --simuler ]] || rm -f "$cpl"
      if (( ok_kodi )); then ligne "Box AM6B+ ($ip, Wi-Fi) : joignable, Kodi JSON-RPC OK"
      else ligne "Box AM6B+ ($ip, Wi-Fi) : joignable mais Kodi JSON-RPC en ERREUR"; prob "Kodi JSON-RPC ne repond pas (box joignable)"; fi
    else
      if [[ -f $cpl ]]; then depuis=$(cat "$cpl"); else depuis=$NOW; [[ $MODE == --simuler ]] || echo "$NOW" > "$cpl"; fi
      duree_h=$(( (NOW-depuis)/3600 ))
      if (( ok_kodi )); then txt_k="Kodi JSON-RPC OK"; else txt_k="Kodi JSON-RPC en ERREUR"; prob "Kodi JSON-RPC ne repond pas (box sur le CPL)"; fi
      if (( NOW-depuis >= SEUIL_CPL_H*3600 - 300 )); then
        ligne "Box AM6B+ : sur le CPL ($ip) depuis $duree_h h, Wi-Fi ($BOX) ABSENT (seuil $SEUIL_CPL_H h) ; $txt_k"
        alerte "Box AM6B+ sur le CPL ($ip) depuis $duree_h h : le Wi-Fi ($BOX) n'est pas revenu (journal /storage/.claude-wifi-watch.log, service wifi-watch)"
      else
        ligne "Box AM6B+ : sur le CPL ($ip) depuis $duree_h h, Wi-Fi ($BOX) absent (seuil d'alerte $SEUIL_CPL_H h ; wifi-watch retente) ; $txt_k"
      fi
    fi
    sante_box "$ip" "$reseau"
  else
    [[ $MODE == --simuler ]] || rm -f "$cpl"
    if [[ -f $ko ]]; then depuis=$(cat "$ko"); else depuis=$NOW; [[ $MODE == --simuler ]] || echo "$NOW" > "$ko"; fi
    duree_h=$(( (NOW-depuis)/3600 ))
    if (( NOW-depuis >= SEUIL_BOX_H*3600 - 300 )); then
      ligne "Box AM6B+ ($BOX${BOX_CPL:+ et $BOX_CPL}) : INJOIGNABLE depuis $duree_h h (seuil $SEUIL_BOX_H h)"; alerte "Box AM6B+ injoignable depuis $duree_h h"
    else
      ligne "Box AM6B+ ($BOX${BOX_CPL:+ et $BOX_CPL}) : injoignable depuis $duree_h h (veille probable, seuil d'alerte $SEUIL_BOX_H h) ; Kodi et sante non testes"
    fi
  fi
}
# sauvegarde hebdomadaire de la box (scripts/sauvegarde-box.sh, timer media-box-sauvegarde.timer) : age de la derniere reussite
check_sauvegarde_box() {
  local f=$ETAT/box-sauvegarde.etat t age_h taille
  [[ -e /etc/systemd/system/media-box-sauvegarde.timer ]] || return 0
  if [[ ! -r $f ]]; then ligne "Sauvegarde de la box : AUCUNE reussite enregistree"; alerte "Sauvegarde de la box : aucune reussite enregistree"; return 0; fi
  t=$(getv "$f" derniere_reussite); taille=$(getv "$f" taille_octets); [[ $t =~ ^[0-9]+$ ]] || t=0
  age_h=$(( (NOW-t)/3600 ))
  ligne "Sauvegarde de la box : derniere reussie il y a $age_h h ($(date -d "@$t" '+%d/%m %H:%M')), $(h "${taille:-0}")"
  [[ -e ${BOX_ABSENCE_INTERRUPTEUR:-$PILE/config/BOX-ABSENTE} ]] && return 0   # box-absence-20261224 : pas d'alerte d'âge pendant la pause d'absence
  (( age_h > SEUIL_SAUV_BOX_H )) && alerte "Derniere sauvegarde de la box il y a $age_h h (> $SEUIL_SAUV_BOX_H h ; la box etait peut-etre en veille a chaque essai horaire)" || true
  systemctl is-failed --quiet media-box-sauvegarde.service && prob "media-box-sauvegarde.service en echec" || true
  return 0
}

# ------------------------------------------------------------------ cloisonnement nftables + journaux docker
check_cloisonnement() {
  if nft list table inet media_isolement >/dev/null 2>&1 && systemctl is-active --quiet media-isolement.service; then
    ligne "Cloisonnement nftables : table media_isolement presente, service actif"
  else ligne "Cloisonnement nftables : ABSENT ou service inactif"; prob "Cloisonnement nftables absent/inactif (scripts/media-isolement.sh --statut)"; fi
}
check_journaux() { # verifie seulement : journaux Docker bornes pour tous les conteneurs media
  local nb=0 mal=() nom t s f
  while IFS='|' read -r nom t s f; do
    [[ -n $nom ]] || continue; nb=$((nb+1))
    [[ $t == json-file && -n $s && $s != '<no value>' && -n $f && $f != '<no value>' ]] || mal+=("${nom#/media-}")
  done < <(docker inspect -f '{{.Name}}|{{.HostConfig.LogConfig.Type}}|{{index .HostConfig.LogConfig.Config "max-size"}}|{{index .HostConfig.LogConfig.Config "max-file"}}' $(docker ps -aq --filter label=com.docker.compose.project=media) 2>/dev/null || true)
  if ((${#mal[@]})); then ligne "Journaux Docker : NON BORNES : ${mal[*]}"; prob "Journaux Docker non bornes : ${mal[*]}"
  else ligne "Journaux Docker : bornes (json-file, taille+rotation) sur $nb conteneurs"; fi
}

# ------------------------------------------------------------------ nettoyage
nettoyer() {
  local sim=0 p d real m age n=0 sup=0
  [[ $OPT == --simuler ]] && sim=1
  echo "Nettoyage des « avant » de plus de $NETT_JOURS jours sous $NETT_RACINE (motifs : ${NETT_MOTIFS[*]})"
  echo "Jamais touches : /var/lib/autre-service/, sauvegardes de la box, autres dossiers de $NETT_RACINE."
  for p in "${NETT_MOTIFS[@]}"; do
    for d in "$NETT_RACINE"/$p; do
      [[ -e $d || -L $d ]] || continue
      n=$((n+1))
      if [[ -L $d || ! -d $d ]]; then echo "  IGNORE (pas un dossier ordinaire) : $d"; continue; fi
      real=$(realpath -e -- "$d")
      case $real in "$NETT_RACINE"/*) ;; *) echo "  IGNORE (hors perimetre) : $d"; continue;; esac
      m=$(find "$real" -printf '%T@\n' | sort -n | tail -1 | cut -d. -f1); m=${m:-$(stat -c %Y "$real")}
      age=$(( (NOW-m)/86400 ))
      if (( age > NETT_JOURS )); then
        if (( sim )); then echo "  [simulation] supprimerait $real (dernier changement il y a $age j, $(du -sh "$real" | cut -f1))"
        else rm -rf --one-file-system -- "$real" && echo "  supprime : $real (il y a $age j)"; fi
        sup=$((sup+1))
      else echo "  conserve : $real ($age j, reste $((NETT_JOURS-age+1)) j)"; fi
    done
  done
  echo "Bilan : $n dossier(s) examine(s), $sup $( ((sim)) && echo 'a supprimer' || echo 'supprime(s)')."
  LIGNES=(); PROBLEMES=(); check_journaux; printf '%s\n' "${LIGNES[@]}"
  ((${#PROBLEMES[@]})) && { printf 'PROBLEME : %s\n' "${PROBLEMES[@]}"; return 1; }
  return 0
}

# ------------------------------------------------------------------ envoi ntfy
envoyer() { # envoyer <titre> <priorite 1-5> <tags> <corps> : publication JSON, jeton via stdin, reponse controlee
  local t=$1 p=$2 g=$3 b; b=$(masquer "$4"); t=$(masquer "$t")
  # 22/12/2026 : titre court sans émoji, icône Lucide par catégorie, priorités cohérentes (problème = haute 4+, information = basse 2)
  if (( p >= 4 )); then g=probleme; elif [[ $t == *ouvelle* ]]; then g=meilleure; p=2; else g=nuit; (( p == 3 )) && p=2; fi
  # notifs-20261223 : envoi par lib_commun.ntfy (politique des notifications : une alerte sonne seulement si un de ses points empêche de regarder,
  # le reste part au bilan du matin ; texte simple). Politique coupée (config/notifs-politique.off) ou lib_commun en échec : envoi direct d'avant.
  if [[ ! -e /srv/media-stack/config/notifs-politique.off && -z ${MEDIA_BILAN_NTFY:-} ]] &&
     printf '%s' "$b" | timeout 40 python3 -I /srv/media-stack/scripts/lib_commun.py ntfy "$t" --priorite "$p" --categorie "$g" --lien "https://station.exemple.ts.net:3010/" >/dev/null 2>&1; then
    echo "ntfy : message confié à lib_commun (politique des notifications, priorite demandee $p)"; return 0
  fi
  local f; f=$(mktemp "$ETAT/.msg.XXXXXX")
  jq -n --arg topic "$NTFY_TOPIC" --arg title "$t" --arg message "$b" --argjson priority "$p" --arg tags "$g" --arg icon "https://station.exemple.ts.net:3010/icons/notif-$g.png" \
    --arg click "https://station.exemple.ts.net:3010/" \
    '{topic:$topic,title:$title,message:$message,priority:$priority,tags:($tags|split(",")),icon:$icon,click:$click,actions:[{action:"view",label:"Ouvrir",url:$click}]}' > "$f"
  local c; c=$(printf 'header = "Authorization: Bearer %s"\n' "$NTFY_TOKEN" | curl -s -m 20 --retry 2 -K - -o /dev/null -w '%{http_code}' -H 'Content-Type: application/json' --data-binary "@$f" "$NTFY/" || echo 000)
  rm -f "$f"
  [[ $c == 200 ]] && echo "ntfy : message envoye (HTTP 200, sujet $NTFY_TOPIC, priorite $p)" || { echo "ntfy : ECHEC de l'envoi (HTTP $c)" >&2; return 1; }
}
sortir() { # sortir <titre> <priorite> <tags> <corps>
  if [[ $MODE == --simuler || $OPT == --simuler ]]; then
    echo "=== [simulation : rien n'est envoye] titre : $1 | priorite $2 ==="; masquer "$4"; echo
  else envoyer "$@"; fi
}

# ------------------------------------------------------------------ programme
if [[ $MODE == --nettoyer ]]; then nettoyer; exit $?; fi
if [[ $MODE == --test-alerte ]]; then
  envoyer "Alerte de test (pile media)" 4 test_tube "Message de test de bilan-media.sh --test-alerte, envoye le $(date '+%d/%m/%Y a %H:%M'). Aucun probleme reel."; exit $?
fi

check_conteneurs
if (( COMPLET )); then check_apps; fi
check_espace; check_smart; check_tests_disques; check_alldebrid; check_corbeille_radarr
if (( COMPLET )); then check_indexeurs; check_files; check_comptes; check_liens_debrid; fi
check_sauvegarde; check_sauvegarde_privee; check_hors_site; check_sauvegarde_box; check_box; check_veille_coreelec; check_veille_firmware
if (( COMPLET )); then check_cloisonnement; check_journaux; fi

if [[ $MODE == --alertes ]]; then
  if ((${#ALERTES[@]})); then
    # 2e passe homepage-ntfy-20261222 : titre court ; avec un seul point, le point lui-même (« Alerte : AllDebrid expire dans 6 j … »)
    if ((${#ALERTES[@]} == 1)); then TA="Alerte : ${ALERTES[0]:0:52}"; else TA="Alerte : ${#ALERTES[@]} points à voir"; fi
    sortir "$TA" 4 warning,rotating_light "$(printf -- '- %s\n' "${ALERTES[@]}")$( ((${#INFOS[@]})) && printf '\nInfo :\n' && printf -- '- %s\n' "${INFOS[@]}" || true)"
  else echo "Aucune alerte (aucun seuil franchi) : rien n'est envoye."; fi
  exit 0
fi

DATE=$(date '+%d/%m/%Y %H:%M')
if ((${#PROBLEMES[@]})); then
  T="Bilan de la semaine : ${#PROBLEMES[@]} problème$( ((${#PROBLEMES[@]} > 1)) && echo s)"; P=4; G=warning   # titre harmonisé 22/12 (date : celle du message)
  CORPS="A TRAITER :"$'\n'"$(printf -- '- %s\n' "${PROBLEMES[@]}")"$'\n'"Detail :"$'\n'"$(printf '%s\n' "${LIGNES[@]}")"
else
  T="Bilan de la semaine : tout va bien"; P=3; G=white_check_mark
  CORPS=$(printf '%s\n' "${LIGNES[@]}")
fi
sortir "$T" "$P" "$G" "$CORPS"
