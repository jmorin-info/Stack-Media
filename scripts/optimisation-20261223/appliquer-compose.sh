#!/usr/bin/env bash
# appliquer-compose.sh (optimisation-20261223) : pose les réglages de sobriété du compose (compose.patch) et recrée la pile, de nuit, au calme.
#   compose.patch : capacité KILL pour les images LinuxServer (Radarr, Sonarr, Prowlarr, Bazarr, Ombi, Samba : arrêt propre en ~9 s au lieu
#   d'un arrêt forcé à 30 s), init pour stream et trailers (arrêt 30 s -> 0,1 s), sondes de santé moins fréquentes une fois démarré
#   (≈ 3 400 -> 1 000 s de CPU par jour) et rapprochées au démarrage (start_interval : pile saine plus tôt).
#   Ni media-demandes ni media-porte ne sont modifiés (le correctif ne les touche pas ; ils sont recréés comme les autres par media-stack).
# Modes :
#   --simuler   n'écrit rien : correctif applicable ?, fenêtre horaire, lecture / transfert, tâches de nuit, téléchargements
#   --appliquer seulement entre 02:00 et 05:00, sans lecture sur la box ni transfert vers le téléphone, sans tâche de nuit active
#               ni téléchargement en cours : copie datée, git apply, docker compose config -q, systemctl restart media-stack,
#               santé des 19 conteneurs (300 s) ; sinon retour automatique (correctif retiré + recréation)
#   --retour    retire le correctif et recrée la pile (mêmes gardes, sans la fenêtre horaire)
# Programmer une seule exécution à 03:30 : systemd-run --on-calendar='*-*-* 03:30:00' --timer-property=RemainAfterElapse=no \
#   --unit=media-optimisation-compose /srv/media-stack/scripts/optimisation-20261223/appliquer-compose.sh --appliquer
set -euo pipefail
PILE=/srv/media-stack; COMPOSE=$PILE/compose.yaml; PATCH=$PILE/scripts/optimisation-20261223/compose.patch
SAUV=/var/lib/autre-service/sauvegardes/optimisation-20261223/recreation-$(date +%Y%m%d-%H%M%S)
TACHES="media-remux-file media-ameliorer media-anime media-qualite-audit media-qualite-dv media-qualite-inventaire media-series-montee media-reperes media-reperes-nouveaux media-rapatriement media-seance media-collections media-trident-hebdo media-trident-kodi media-trident-corbeille media-sauvegarde media-bazarr-synchro-lot media-config-restauration media-integrite media-remplacements-langue media-ecoute-langues"
MODE=${1:-}
case "$MODE" in --simuler|--appliquer|--retour) ;; *) echo "usage : $0 --simuler|--appliquer|--retour" >&2; exit 2;; esac
log() { echo "$(date '+%F %T') $*"; }
dans_fenetre() { local n; n=$(date +%H:%M); [[ ! $n < 02:00 && $n < 05:00 ]]; }
pose() { git -C "$PILE" apply --check -R "$PATCH" 2>/dev/null; }          # 0 = correctif déjà posé

calme() {   # 0 = on peut recréer ; sinon affiche le motif
  local tel sortie hote t n
  tel=$(curl -s -m 5 http://127.0.0.1:8480/__porte/etat 2>/dev/null | python3 -I -c 'import json,sys; print(json.load(sys.stdin).get("en_cours", 0))' 2>/dev/null || echo 0)
  [[ ${tel:-0} =~ ^[0-9]+$ ]] && (( tel > 0 )) && { log "attente : $tel transfert(s) vers le téléphone"; return 1; }
  if sortie=$(python3 -I "$PILE/outils/box/kodi-rpc.py" Player.GetActivePlayers 2>/dev/null); then   # lecture seule
    python3 -I -c 'import json,sys; sys.exit(0 if json.loads(sys.stdin.read()).get("result") == [] else 1)' <<<"$sortie" 2>/dev/null \
      || { log "attente : lecture en cours sur la box (ou réponse inattendue)"; return 1; }
  else
    hote=$(sed -n 's/^COREELEC_HOST=//p' "$PILE/secrets/media.env" 2>/dev/null | tail -1 || true)
    [[ -n $hote ]] && ping -c1 -W2 "$hote" >/dev/null 2>&1 && { log "attente : la box répond au ping mais pas à Kodi (doute)"; return 1; }
  fi
  for t in $TACHES; do systemctl is-active --quiet "$t.service" 2>/dev/null && { log "attente : $t en cours"; return 1; }; done
  # téléchargements : files Radarr / Sonarr (clés lues par lib_commun, jamais affichées)
  n=$(python3 -I - "$PILE/scripts" <<'EOF' 2>/dev/null || echo "?"
import sys, json, urllib.request
sys.path.insert(0, sys.argv[1]); import lib_commun as lc
total = 0
for port, cle in ((7878, 'RADARR_API_KEY'), (8989, 'SONARR_API_KEY')):
    r = urllib.request.Request('http://127.0.0.1:%d/api/v3/queue/status' % port, headers={'X-Api-Key': lc.env(cle)})
    total += int(json.load(urllib.request.urlopen(r, timeout=15)).get('totalCount', 0))
print(total)
EOF
)
  [[ $n == 0 ]] || { log "attente : téléchargements en file Radarr/Sonarr : $n"; return 1; }
  log "calme : aucune lecture, aucun transfert, aucune tâche de nuit, aucun téléchargement"; return 0
}

sains() {   # les 19 conteneurs tournent et sont « healthy » (ou sans sonde)
  local n ok=0 tot=0
  while read -r n; do
    [[ -n $n ]] || continue; tot=$((tot+1))
    [[ $(docker inspect -f '{{.State.Running}} {{if .State.Health}}{{.State.Health.Status}}{{else}}sans-sonde{{end}}' "$n" 2>/dev/null || echo absent) =~ ^true\ (healthy|sans-sonde)$ ]] && ok=$((ok+1))
  done < <(docker compose -p media -f "$COMPOSE" ps -a --format '{{.Name}}')
  (( tot == 19 && ok == 19 ))
}
recreer() {   # recrée et mesure la remise en route
  local t0=$SECONDS
  systemctl restart media-stack || true
  while (( SECONDS - t0 < 300 )); do sains && { log "pile saine en $((SECONDS - t0)) s (arrêt + démarrage)"; return 0; }; sleep 2; done
  return 1
}

if [[ $MODE == --simuler ]]; then
  if pose; then echo "correctif : déjà posé"; elif git -C "$PILE" apply --check "$PATCH" 2>/dev/null; then echo "correctif : applicable"; else echo "correctif : NON applicable (compose modifié depuis ; à refaire)"; fi
  dans_fenetre && echo "fenêtre 02:00-05:00 : oui" || echo "fenêtre 02:00-05:00 : non (--appliquer refuserait maintenant)"
  calme || true
  echo "(simulation : rien écrit, rien recréé)"; exit 0
fi

if [[ $MODE == --appliquer ]]; then
  pose && { log "correctif déjà posé : rien à faire"; exit 0; }
  dans_fenetre || { log "REFUS : hors de la fenêtre 02:00-05:00"; exit 3; }
  git -C "$PILE" apply --check "$PATCH" || { log "REFUS : correctif non applicable (compose modifié depuis)"; exit 3; }
else
  pose || { log "correctif non posé : rien à retirer"; exit 0; }
fi
calme || { log "REFUS : pas le calme ; relancer plus tard"; exit 3; }
mkdir -p "$SAUV"; cp -p "$COMPOSE" "$SAUV/compose.yaml.avant"
if [[ $MODE == --appliquer ]]; then git -C "$PILE" apply "$PATCH"; else git -C "$PILE" apply -R "$PATCH"; fi
if ! docker compose -p media -f "$COMPOSE" config -q; then cp -p "$SAUV/compose.yaml.avant" "$COMPOSE"; log "ÉCHEC : compose invalide, remis tel quel, rien recréé"; exit 1; fi
log "$MODE : compose modifié (copie : $SAUV/compose.yaml.avant), recréation de la pile"
if recreer; then log "OK"; exit 0; fi
log "pile non saine après 300 s : retour au compose d'avant et recréation"
cp -p "$SAUV/compose.yaml.avant" "$COMPOSE"; recreer && { log "retour fait, pile saine"; exit 1; }
log "RETOUR INCOMPLET : voir docker compose -p media ps"; exit 1
