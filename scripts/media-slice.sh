#!/usr/bin/env bash
# media-slice.sh : place les 19 conteneurs de la pile média dans la tranche systemd dédiée media.slice (audit perf 22/12/2026, proposition 1).
#   --simuler            n'écrit rien : état de la tranche, du compose, des 19 conteneurs, fenêtre horaire, lecture en cours sur la box
#   --appliquer          recrée les 19 conteneurs dans media.slice, SEULEMENT si : nuit (02:00-05:00) ET aucune lecture sur la box
#                        (outils/box/kodi-rpc.py Player.GetActivePlayers vide ; box injoignable ET sans réponse au ping = pas de lecture ;
#                        box qui répond au ping sans répondre à Kodi = doute = on attend). Hors fenêtre : refus (code 3). Lecture en cours : attente
#                        par pas de 10 min jusqu'à la fin de la fenêtre, puis abandon (code 3, notification).
#                        Contrôle de santé des 19 après recréation (5 min) ; sinon RETOUR ARRIÈRE AUTOMATIQUE (retour + nouvelle recréation) ; ntfy du résultat.
#   --retour             remet le défaut du compose sur si-interactif.slice (celle du démon Docker) et recrée la pile (mêmes gardes sauf la fenêtre horaire)
#   --programmer [HH:MM] programme UNE exécution de --appliquer (minuterie transitoire systemd-run, prochaine occurrence de HH:MM, défaut 03:30)
# Recréation = `systemctl restart media-stack` (down + démontage FUSE orphelin + up --wait : chemin documenté, rejoue isolement et relais assistant).
# compose.yaml : `cgroup_parent: ${MEDIA_CGROUP_PARENT:-media.slice}` dans l'ancre x-commun. Variable d'environnement MEDIA_CGROUP_PARENT pour forcer.
# Sauvegardes avant : /var/lib/autre-service/sauvegardes/media-slice-AAAAMMJJ-HHMMSS/ (compose.yaml, états des conteneurs).
# Variables d'essai : MEDIA_SLICE_COMPOSE, MEDIA_SLICE_PROJET, MEDIA_SLICE_ATTENDUS, MEDIA_SLICE_RECREER (commande), MEDIA_SLICE_RPC (commande), MEDIA_SLICE_DEBUT/FIN, MEDIA_SLICE_SANTE_S, MEDIA_SLICE_PAS_NTFY, MEDIA_SLICE_PAS_S.
set -euo pipefail
PILE=/srv/media-stack
COMPOSE=${MEDIA_SLICE_COMPOSE:-$PILE/compose.yaml}
PROJET=${MEDIA_SLICE_PROJET:-media}
ATTENDUS=${MEDIA_SLICE_ATTENDUS:-19}   # 18 depuis media-mobile-flux (22/12/2026) ; 19 depuis media-porte (pwa-flux-20261223)
DEBUT=${MEDIA_SLICE_DEBUT:-02:00}; FIN=${MEDIA_SLICE_FIN:-05:00}
SANTE_S=${MEDIA_SLICE_SANTE_S:-300}; PAS_S=${MEDIA_SLICE_PAS_S:-300}
# tâches de nuit qui lisent la bibliothèque / le montage AllDebrid : on attend qu'elles aient fini (une coupure du montage leur donnerait de faux « liens cassés »)
# sauf media-integrite (nuit entière jusqu'à 05:45, reprenable : SIGTERM propre, état enregistré) : arrêtée avant, relancée après.
TACHES=${MEDIA_SLICE_TACHES:-"media-remux-file media-ameliorer media-anime media-qualite-audit media-qualite-dv media-qualite-inventaire media-series-montee media-reperes media-reperes-nouveaux media-rapatriement media-seance media-collections media-trident-hebdo media-trident-kodi media-trident-corbeille media-sauvegarde media-bazarr-synchro-lot media-config-restauration"}
# 22/12/2026 (suite audit automatisations § 5.7) : + media-bazarr-synchro-lot et media-remux-file. Elles restent aussi dans TACHES (attendues d'abord) :
# REPRENABLES ne joue donc que si l'une démarre entre la fin de l'attente et la recréation (arrêtée puis relancée après).
REPRENABLES=${MEDIA_SLICE_REPRENABLES:-"media-integrite media-bazarr-synchro-lot media-remux-file"}
RECREER=${MEDIA_SLICE_RECREER:-systemctl restart media-stack}
RPC=${MEDIA_SLICE_RPC:-python3 -I $PILE/outils/box/kodi-rpc.py Player.GetActivePlayers}
TRANCHE=media.slice; ANCIENNE=si-interactif.slice
UNITE_SRC=$PILE/scripts/media.slice; UNITE=/etc/systemd/system/media.slice
MODE=${1:-}; ARG=${2:-}
case "$MODE" in --simuler|--appliquer|--retour|--programmer) ;; *) echo "usage : $0 --simuler|--appliquer|--retour|--programmer [HH:MM]" >&2; exit 2;; esac

horodatage() { date '+%F %T'; }
log() { echo "$(horodatage) $*"; }
notifier() {   # titre, message, priorité (le jeton reste dans lib_commun : jamais en argument)
  [[ -z ${MEDIA_SLICE_PAS_NTFY:-} ]] || { log "ntfy (désactivée pour l'essai) : $1"; return 0; }
  # bilan-matin-20261223 : la nuit, priorité < 5 (fait, reporté, retour fait) -> sujet media-nuit, repris par le bilan du matin ; 5 (retour incomplet) reste poussé
  python3 -I -c 'import sys; sys.path.insert(0, sys.argv[1]); import lib_commun as lc
try:
    import nuit_calme; s = nuit_calme.sujet(urgent=int(sys.argv[4]) >= 5)
except Exception:
    s = None
lc.ntfy(sys.argv[2], sys.argv[3], priorite=int(sys.argv[4]), tags=["package"], topic=s)' \
    "$PILE/scripts" "$1" "$2" "${3:-3}" >/dev/null 2>&1 || log "ntfy : non envoyée"
}
dc() { docker compose -p "$PROJET" --project-directory "$(dirname "$COMPOSE")" -f "$COMPOSE" "$@"; }
noms() { dc config --format json | python3 -I -c 'import json,sys; print("\n".join(sorted(s.get("container_name") or k for k,s in json.load(sys.stdin)["services"].items())))'; }
defaut_compose() { sed -n 's/.*cgroup_parent: *\${MEDIA_CGROUP_PARENT:-\([^}]*\)}.*/\1/p' "$COMPOSE" | head -1; }

dans_fenetre() { local n; n=$(date +%H:%M); [[ ! $n < $DEBUT && $n < $FIN ]]; }

# 0 = lecture en cours ou doute ; 1 = aucune lecture
lecture_en_cours() {
  local sortie rc=0 hote tel
  # pwa-flux-20261223 : lecture ou téléchargement en cours sur un téléphone (fichiers envoyés par media-porte) = lecture : on attend
  tel=$(curl -s -m 5 http://127.0.0.1:8480/__porte/etat 2>/dev/null | python3 -I -c 'import json,sys; print(json.load(sys.stdin).get("en_cours", 0))' 2>/dev/null || echo 0)
  if [[ ${tel:-0} =~ ^[0-9]+$ ]] && (( tel > 0 )); then log "téléphone : $tel transfert(s) en cours (media-porte) : lecture"; return 0; fi
  sortie=$($RPC 2>/dev/null) || rc=$?
  if (( rc == 0 )); then
    if python3 -I -c 'import json,sys; r=json.loads(sys.stdin.read()); sys.exit(0 if r.get("result") == [] else 1)' <<<"$sortie" 2>/dev/null; then
      log "box : aucune lecture (Player.GetActivePlayers vide)"; return 1
    fi
    log "box : lecture en cours ou réponse inattendue"; return 0
  fi
  hote=$(sed -n 's/^COREELEC_HOST=//p' "$PILE/secrets/media.env" 2>/dev/null | tail -1 || true)
  if [[ -n $hote ]] && ping -c1 -W2 "$hote" >/dev/null 2>&1; then
    log "box : répond au ping mais pas à Kodi : doute, traitée comme lecture possible"; return 0
  fi
  log "box injoignable (ni Kodi ni ping) : aucune lecture possible"; return 1
}

taches_actives() {   # unités bloquantes actuellement actives (une par ligne)
  local u; for u in $TACHES; do systemctl is-active --quiet "$u.service" 2>/dev/null && echo "$u" || true; done
}

etat_conteneurs() {   # nom | tranche demandée | sain ? (pour --simuler et le contrôle)
  local n sante run parent
  while read -r n; do
    [[ -n $n ]] || continue
    if ! docker inspect "$n" >/dev/null 2>&1; then echo "$n | absent"; continue; fi
    run=$(docker inspect -f '{{.State.Running}}' "$n"); sante=$(docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}sans-sonde{{end}}' "$n")
    parent=$(docker inspect -f '{{.HostConfig.CgroupParent}}' "$n")
    echo "$n | parent=${parent:-défaut} | running=$run | santé=$sante"
  done < <(noms)
}

sains() {   # 0 si les ATTENDUS conteneurs tournent et sont sains (sonde « healthy » ou pas de sonde) ; liste les autres sur stderr
  local n ok=0 mauvais=()
  while read -r n; do
    [[ -n $n ]] || continue
    if [[ $(docker inspect -f '{{.State.Running}} {{if .State.Health}}{{.State.Health.Status}}{{else}}sans-sonde{{end}}' "$n" 2>/dev/null || echo "absent") =~ ^true\ (healthy|sans-sonde)$ ]]; then ok=$((ok+1)); else mauvais+=("$n"); fi
  done < <(noms)
  (( ${#mauvais[@]} )) && echo "non sains : ${mauvais[*]}" >&2
  [[ $ok -eq $ATTENDUS ]]
}

montage_ok() {   # Decypharr : montage AllDebrid lisible sur l'hôte (seulement pour la vraie pile)
  [[ $PROJET == media && -z ${MEDIA_SLICE_COMPOSE:-} ]] || return 0
  local deb; deb=$(sed -n 's/^DEBRID_MOUNT=//p' "$PILE/.env" | tail -1)
  timeout 20 ls "$deb/alldebrid" >/dev/null 2>&1
}

dans_tranche() {   # les conteneurs sont-ils dans $1 ? (CgroupParent + dossier cgroup réel)
  local n id
  while read -r n; do
    [[ -n $n ]] || continue
    [[ $(docker inspect -f '{{.HostConfig.CgroupParent}}' "$n") == "$1" ]] || return 1
    id=$(docker inspect -f '{{.Id}}' "$n")
    [[ ! -d /sys/fs/cgroup/$1 || -d /sys/fs/cgroup/$1/docker-$id.scope ]] || return 1
  done < <(noms)
}

attendre_sante() {   # SANTE_S secondes au plus
  local t0=$SECONDS
  while (( SECONDS - t0 < SANTE_S )); do
    if sains 2>/dev/null && montage_ok; then log "santé : $ATTENDUS/$ATTENDUS sains en $((SECONDS - t0)) s"; return 0; fi
    sleep 10
  done
  sains || true; return 1
}

installer_tranche() {
  [[ $PROJET == media ]] || return 0
  if ! cmp -s "$UNITE_SRC" "$UNITE" 2>/dev/null; then install -m 644 "$UNITE_SRC" "$UNITE"; systemctl daemon-reload; log "tranche installée : $UNITE"; fi
}

if [[ $MODE == --simuler ]]; then
  echo "== media-slice.sh : simulation (rien n'est écrit)"
  echo "tranche : $( [[ -f $UNITE ]] && { cmp -s "$UNITE_SRC" "$UNITE" && echo 'installée, identique à scripts/' || echo 'installée mais DIFFÉRENTE de scripts/'; } || echo "non installée (sera copiée par --appliquer)")"
  echo "compose : défaut cgroup_parent = $(defaut_compose || true) ; daemon Docker : $(grep -o '"cgroup-parent": *"[^"]*"' /etc/docker/daemon.json 2>/dev/null || echo 'aucun')"
  echo "conteneurs attendus : $ATTENDUS ; trouvés dans la configuration : $(noms | wc -l)"
  etat_conteneurs | sed 's/^/  /'
  dans_fenetre && echo "fenêtre $DEBUT-$FIN : OUI (il est $(date +%H:%M))" || echo "fenêtre $DEBUT-$FIN : NON (il est $(date +%H:%M)) : --appliquer refuserait maintenant"
  if lecture_en_cours; then echo "lecture : EN COURS ou doute : --appliquer attendrait"; else echo "lecture : aucune : --appliquer pourrait recréer"; fi
  echo "minuterie transitoire : $(systemctl list-timers media-slice-nuit.timer --no-pager 2>/dev/null | sed -n 2p | cut -c1-80 || true)"
  echo "plan : copie de compose.yaml et états -> sauvegarde datée ; $RECREER ; santé ${SANTE_S}s ; sinon retour (défaut $ANCIENNE) + recréation ; ntfy"
  exit 0
fi

if [[ $MODE == --programmer ]]; then
  H=${ARG:-03:30}; [[ $H =~ ^[0-2][0-9]:[0-5][0-9]$ ]] || { echo "heure invalide : $H" >&2; exit 2; }
  cible=$(date -d "today $H" +%s); (( cible > $(date +%s) + 60 )) || cible=$(date -d "tomorrow $H" +%s)
  quand=$(date -d "@$cible" '+%F %T')
  systemctl stop media-slice-nuit.timer media-slice-nuit.service 2>/dev/null || true
  systemd-run --unit=media-slice-nuit --description="media.slice : recréation unique des conteneurs de la pile (nuit)" \
    --on-calendar="$quand" --timer-property=AccuracySec=1s --timer-property=RemainAfterElapse=no \
    -p Type=oneshot -p TimeoutStartSec=3h -p OnFailure=media-notifier-echec@media-slice-nuit.service \
    "$PILE/scripts/media-slice.sh" --appliquer
  log "programmé : $quand (media-slice-nuit.timer, transitoire : disparaît au redémarrage de la station)"
  exit 0
fi

# --- appliquer / retour
exec 9>/run/lock/media-slice.lock; flock -n 9 || { echo "une opération media-slice est déjà en cours" >&2; exit 1; }
cd "$PILE"
SAUV=/var/lib/autre-service/sauvegardes/media-slice-$(date +%Y%m%d-%H%M%S); mkdir -p "$SAUV"; chmod 700 "$SAUV"
exec > >(tee -a "$SAUV/journal.log") 2>&1
log "== media-slice.sh $MODE (sauvegarde $SAUV)"

if [[ $MODE == --appliquer ]]; then
  if ! dans_fenetre; then log "REFUS : hors de la fenêtre $DEBUT-$FIN (il est $(date +%H:%M)) ; rien n'est modifié"; exit 3; fi
  if [[ $(defaut_compose) != "$TRANCHE" ]]; then log "REFUS : le défaut cgroup_parent du compose n'est pas $TRANCHE ($(defaut_compose || true))"; exit 3; fi
  if dans_tranche "$TRANCHE" 2>/dev/null; then log "rien à faire : les $ATTENDUS conteneurs sont déjà dans $TRANCHE"; exit 0; fi
fi
(( $(noms | wc -l) == ATTENDUS )) || { log "REFUS : $(noms | wc -l) conteneurs dans la configuration au lieu de $ATTENDUS"; exit 3; }

# attente de la fin d'une lecture (par pas de 10 min, jusqu'à la fin de la fenêtre pour --appliquer)
while :; do
  motif=""
  if lecture_en_cours; then motif="lecture en cours (ou doute) sur la box"; fi
  actives=$(taches_actives | tr '\n' ' ')
  if [[ -n $actives ]]; then motif="${motif:+$motif ; }tâches de nuit actives : $actives"; fi
  [[ -n $motif ]] || break
  if [[ $MODE == --appliquer ]] && ! dans_fenetre; then
    log "ABANDON : $motif, à la fin de la fenêtre ; rien n'est modifié"
    notifier "media.slice : reporté" "Conteneurs non recréés ($motif pendant toute la fenêtre $DEBUT-$FIN). Relancer : media-slice.sh --programmer" 3
    exit 3
  fi
  if [[ $MODE == --retour ]]; then log "REFUS : $motif ; relancer plus tard"; exit 3; fi
  log "attente $((PAS_S / 60)) min ($motif)"; sleep "$PAS_S"
done
REPRISE=()
for u in $REPRENABLES; do
  if systemctl is-active --quiet "$u.service" 2>/dev/null; then log "arrêt propre de $u (relancé après la recréation)"; systemctl stop "$u.service" || true; REPRISE+=("$u"); fi
done
reprendre() { local u; for u in "${REPRISE[@]}"; do log "relance de $u"; systemctl start --no-block "$u.service" || true; done; }

cp -p "$COMPOSE" "$SAUV/compose.yaml.avant"; etat_conteneurs > "$SAUV/etat-avant.txt" || true

fixer_defaut() {   # $1 = tranche par défaut du compose
  sed -i "s/\(cgroup_parent: *\${MEDIA_CGROUP_PARENT:-\)[^}]*}/\1$1}/" "$COMPOSE"
}

retour_arriere() {   # $1 = raison
  log "RETOUR ARRIÈRE ($1) : défaut du compose -> $ANCIENNE, recréation"
  fixer_defaut "$ANCIENNE"
  $RECREER || log "ATTENTION : la recréation de retour a renvoyé une erreur"
  if attendre_sante; then
    log "retour : $ATTENDUS/$ATTENDUS sains dans $ANCIENNE"; return 0
  fi
  log "ATTENTION : après le retour, des conteneurs ne sont toujours pas sains"; return 1
}

if [[ $MODE == --retour ]]; then
  fixer_defaut "$ANCIENNE"; log "défaut du compose remis sur $ANCIENNE ; recréation"
  $RECREER || true
  if attendre_sante; then log "OK : $ATTENDUS/$ATTENDUS sains"; reprendre; notifier "media.slice : retour fait" "Les $ATTENDUS conteneurs sont revenus dans $ANCIENNE, tous sains." 3; exit 0; fi
  notifier "media.slice : retour INCOMPLET" "Des conteneurs ne sont pas sains après le retour : voir $SAUV/journal.log" 5; exit 1
fi

installer_tranche
log "recréation des conteneurs dans $TRANCHE : $RECREER"
rc=0; $RECREER || rc=$?
(( rc == 0 )) || log "la commande de recréation a renvoyé $rc"
if (( rc == 0 )) && attendre_sante && dans_tranche "$TRANCHE"; then
  log "OK : $ATTENDUS conteneurs sains dans $TRANCHE ($(systemctl show "$TRANCHE" -p CPUWeight -p MemoryHigh 2>/dev/null | tr '\n' ' '))"
  etat_conteneurs > "$SAUV/etat-apres.txt" || true
  reprendre
  notifier "media.slice : fait" "Les $ATTENDUS conteneurs media-* sont dans $TRANCHE (poids CPU/IO 20, MemoryHigh 12 Go), tous sains. Journal : $SAUV/journal.log" 3
  exit 0
fi
etat_conteneurs > "$SAUV/etat-echec.txt" || true
if retour_arriere "santé ou tranche non conforme après 5 min"; then
  reprendre
  notifier "media.slice : échec, retour fait" "Les conteneurs n'étaient pas tous sains dans $TRANCHE : retour automatique dans $ANCIENNE effectué, tous sains. Détail : $SAUV/" 4
else
  notifier "media.slice : ÉCHEC, retour incomplet" "Conteneurs non sains même après retour arrière : intervention nécessaire. Journal : $SAUV/journal.log" 5
fi
exit 1
