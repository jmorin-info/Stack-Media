#!/usr/bin/env bash
# restauration-essai-complet.sh : essai de restauration COMPLET de la pile média, rejouable (chantier restauration-essai-20261222).
# Restaure la dernière sauvegarde chiffrée des configurations (sauvegarder-configs.sh) dans un dossier d'essai, puis DÉMARRE une copie
# de la pile sous un AUTRE nom de projet Compose, sur un réseau Docker INTERNE (ni Internet ni LAN : aucune requête vers les indexeurs,
# AllDebrid, la box, ntfy.sh, TMDb), SANS port publié, avec des montages média FACTICES vides en lecture seule, sans aucune unité systemd.
# Vérifie appli par appli que la copie retrouve ses données (comparaison aux chiffres de la pile réelle, lus en GET / sqlite mode=ro),
# puis supprime tout (conteneurs, réseau, dossier d'essai) et contrôle que les conteneurs réels n'ont pas bougé.
#   --simuler            contrôles préalables + plan ; n'écrit rien, ne démarre rien
#   --lancer [--garder]  essai complet (≈ 10 min) ; --garder laisse la copie démarrée pour l'explorer (puis --nettoyer)
#   --nettoyer           arrête et supprime la copie (projet d'essai seulement), le réseau, le dossier d'essai ; contrôle qu'il ne reste rien
# Garde-fous : le projet « media » n'est JAMAIS visé (refus si PROJET=media) ; aucune commande compose sans « -p $PROJET » ;
#   les fichiers réels ne sont lus qu'en lecture ; les secrets restaurés restent en 600 dans le dossier d'essai (700) et sont supprimés.
# Variables : ESSAI_DIR (/srv/restauration-essai), ESSAI_PROJET (restau-essai), ESSAI_RESEAU (172.31.199.0/24), ESSAI_PONT (br-restessai),
#   ESSAI_ARCHIVE (défaut : la plus récente de /var/lib/media-sauvegardes), ESSAI_RAPPORTS (/var/lib/media-restauration-essai).
# Rapport (sans secret) : $ESSAI_RAPPORTS/AAAAMMJJ-HHMMSS/{rapport.txt,reel.json,essai.json}. Code : 0 OK, 1 écart ou échec, 2 usage.
set -euo pipefail
PILE=/srv/media-stack
ESSAI=${ESSAI_DIR:-/srv/restauration-essai}
PROJET=${ESSAI_PROJET:-restau-essai}
RESEAU=${ESSAI_RESEAU:-172.31.199.0/24}
PONT=${ESSAI_PONT:-br-restessai}
DEST2=${MEDIA_SAUV_DEST2:-/var/lib/media-sauvegardes}
CLE=${MEDIA_SAUV_CLE:-$PILE/secrets/sauvegarde-config.cle}
RAPPORTS=${ESSAI_RAPPORTS:-/var/lib/media-restauration-essai}
AIDE=$PILE/scripts/restauration-essai.py
MODE=${1:-}; GARDER=${2:-}
case "$MODE" in --simuler|--lancer|--nettoyer) ;; *) echo "usage : $0 --simuler | --lancer [--garder] | --nettoyer" >&2; exit 2;; esac
[[ $(id -u) == 0 ]] || { echo "à lancer en root" >&2; exit 2; }
[[ $PROJET != media && $PROJET =~ ^[a-z0-9][a-z0-9_-]+$ ]] || { echo "nom de projet refusé : $PROJET" >&2; exit 2; }
[[ $ESSAI == /srv/restauration-essai* || $ESSAI == /var/tmp/restauration-essai* ]] || { echo "dossier d'essai refusé : $ESSAI" >&2; exit 2; }
DC=(docker compose -p "$PROJET" -f "$ESSAI/compose-essai.json")
lent() { ionice -c3 nice -n19 "$@"; }
t0=$(date +%s); etape() { echo "[$(date +%H:%M:%S) +$(( $(date +%s) - t0 ))s] $*"; }
reel_etat() { docker ps -a --filter label=com.docker.compose.project=media --format '{{.ID}}' | xargs -r docker inspect --format '{{.Name}} {{.Id}} {{.State.StartedAt}} {{.State.Status}} {{.RestartCount}}' | sort; }
archive() { [[ -n ${ESSAI_ARCHIVE:-} ]] && { echo "$ESSAI_ARCHIVE"; return; }; ls -1 "$DEST2"/media-config-*.tar.zst.gpg 2>/dev/null | sort | tail -1; }

nettoyer() {
  etape "nettoyage du projet $PROJET (jamais « media »)"
  if [[ -f $ESSAI/compose-essai.json ]]; then "${DC[@]}" down -v --remove-orphans --timeout 30 2>&1 | tail -3 || true; fi
  docker ps -aq --filter "label=com.docker.compose.project=$PROJET" | xargs -r docker rm -f >/dev/null
  docker ps -aq --filter "name=^$PROJET-" | xargs -r docker rm -f >/dev/null
  docker network rm "$PROJET-net" >/dev/null 2>&1 || true
  docker volume ls -q --filter "label=com.docker.compose.project=$PROJET" | xargs -r docker volume rm >/dev/null
  [[ -d $ESSAI ]] && rm -rf --one-file-system "$ESSAI"
  local reste=0
  [[ -z $(docker ps -aq --filter "label=com.docker.compose.project=$PROJET") ]] || { echo "  RESTE des conteneurs" >&2; reste=1; }
  [[ -z $(docker ps -aq --filter "name=^$PROJET-") ]] || { echo "  RESTE la sonde" >&2; reste=1; }
  docker network inspect "$PROJET-net" >/dev/null 2>&1 && { echo "  RESTE le réseau" >&2; reste=1; }
  [[ -z $(docker volume ls -q --filter "label=com.docker.compose.project=$PROJET") ]] || { echo "  RESTE des volumes" >&2; reste=1; }
  ip link show "$PONT" >/dev/null 2>&1 && { echo "  RESTE l'interface $PONT" >&2; reste=1; }
  [[ -e $ESSAI ]] && { echo "  RESTE le dossier $ESSAI" >&2; reste=1; }
  [[ $reste == 0 ]] && etape "rien ne reste (conteneurs, réseau, volumes, interface, dossier)"
  return $reste
}

if [[ $MODE == --nettoyer ]]; then nettoyer; exit $?; fi

A=$(archive)
prealables() {
  local ok=0
  [[ -n $A && -f $A ]] && echo "archive : $A ($(du -h "$A" | cut -f1), $(( ( $(date +%s) - $(stat -c %Y "$A") ) / 3600 )) h)" || { echo "ERREUR : aucune archive chiffrée dans $DEST2" >&2; ok=1; }
  [[ -s $CLE ]] && echo "clé de déchiffrement : présente (600)" || { echo "ERREUR : clé absente : $CLE" >&2; ok=1; }
  [[ -e $ESSAI ]] && { echo "ERREUR : $ESSAI existe déjà (essai précédent ? $0 --nettoyer)" >&2; ok=1; }
  docker network inspect "$PROJET-net" >/dev/null 2>&1 && { echo "ERREUR : réseau $PROJET-net déjà présent" >&2; ok=1; }
  docker network inspect $(docker network ls -q) --format '{{range .IPAM.Config}}{{.Subnet}} {{end}}' | grep -qw "$RESEAU" && { echo "ERREUR : sous-réseau $RESEAU déjà pris" >&2; ok=1; }
  ip link show "$PONT" >/dev/null 2>&1 && { echo "ERREUR : interface $PONT déjà présente" >&2; ok=1; }
  local libre; libre=$(df -B1 --output=avail "$(dirname "$ESSAI")" | tail -1)
  [[ -n $A && -f $A ]] && (( libre < $(stat -c %s "$A") * 6 + 5*1024**3 )) && { echo "ERREUR : place insuffisante sous $(dirname "$ESSAI")" >&2; ok=1; }
  echo "place libre sous $(dirname "$ESSAI") : $(( libre / 1024**3 )) Gio ; conteneurs réels : $(reel_etat | wc -l)"
  return $ok
}

if [[ $MODE == --simuler ]]; then
  echo "[simulation] essai complet de restauration : projet $PROJET, réseau interne $PROJET-net ($RESEAU, pont $PONT), dossier $ESSAI (700)"
  prealables || exit 1
  echo "[simulation] étapes : 1) relevé des conteneurs réels 2) chiffres de la pile réelle (GET + sqlite mode=ro) 3) sha256, déchiffrement en flux, extraction"
  echo "              4) compose isolé (0 port, réseau interne, montages factices ro) 5) démarrage + attente 6) chiffres de la copie, isolement"
  echo "              7) comparaison 8) nettoyage complet et contrôle 9) conteneurs réels inchangés (mêmes Id et heures de démarrage)"
  exit 0
fi

# ------------------------------------------------------------------ --lancer
exec 9>/run/lock/media-restauration-essai.lock; flock -n 9 || { echo "un essai est déjà en cours" >&2; exit 1; }
prealables || exit 1
TS=$(date +%Y%m%d-%H%M%S); OUT=$RAPPORTS/$TS
umask 077; mkdir -p "$OUT"; chmod 700 "$RAPPORTS" "$OUT"
exec > >(tee -a "$OUT/rapport.txt") 2>&1
[[ $GARDER == --garder ]] || trap 'nettoyer || true' EXIT
reel_etat > "$OUT/reel-avant.txt"
etape "1/8 pile réelle : $(wc -l < "$OUT/reel-avant.txt") conteneurs relevés (Id, heure de démarrage)"
etape "2/8 chiffres de la pile réelle (lecture seule)"
python3 -I "$AIDE" mesurer reel "$PILE" "$OUT/reel.json"

etape "3/8 restauration de $(basename "$A")"
mkdir -m 700 "$ESSAI"; R=$ESSAI/racine; mkdir -m 700 "$R"
GNUPGHOME=$(mktemp -d "$ESSAI/gnupg.XXXXXX"); export GNUPGHOME
if (cd "$(dirname "$A")" && sha256sum -c --quiet "$(basename "$A").sha256"); then etape "    sha256 : OK"; else echo "ÉCHEC : sha256 de l'archive" >&2; exit 1; fi
t_r=$(date +%s)
lent gpg --batch --quiet --no-tty --pinentry-mode loopback --passphrase-file "$CLE" --decrypt "$A" | lent zstd -dcq | lent tar -xpf - -C "$R" --numeric-owner
gpgconf --kill gpg-agent >/dev/null 2>&1 || true; rm -rf "$GNUPGHOME"; unset GNUPGHOME
etape "    extraction : $(( $(date +%s) - t_r )) s, $(du -sh "$R" | cut -f1), $(find "$R" -type f | wc -l) fichiers"
P=$R/srv/media-stack
[[ -f $P/compose.yaml && -f $P/.env && -d $P/secrets ]] || { echo "ÉCHEC : compose.yaml, .env ou secrets/ absent de la copie" >&2; exit 1; }
echo "    secrets restaurés : $(find "$P/secrets" -type f | wc -l) fichiers, droits : $(find "$P/secrets" -type f -printf '%m\n' | sort | uniq -c | tr '\n' ' ')"

etape "4/8 compose isolé"
F=$ESSAI/factice; mkdir -p "$F/bibliotheque"/{movies,tv,trailers-trident,.cache-debrid,.decypharr-symlinks} "$F/debrid"
mkdir -p "$P/cache/decypharr" "$P/cache/trailers"; chown -R 985:966 "$P/cache" "$F"   # cache/ n'est pas sauvegardé (régénérable) : recréé vide
{ grep -vE '^(LIBRARY_ROOT|DEBRID_MOUNT|LAN_IP|MEDIA_CGROUP_PARENT)=' "$P/.env"
  echo "LIBRARY_ROOT=$F/bibliotheque"; echo "DEBRID_MOUNT=$F/debrid"; echo "LAN_IP=127.0.0.1"; echo "MEDIA_CGROUP_PARENT=media.slice"; } > "$ESSAI/essai.env"
docker compose --project-directory "$P" -f "$P/compose.yaml" --env-file "$ESSAI/essai.env" -p "$PROJET" config --format json --no-env-resolution > "$ESSAI/compose-brut.json"
python3 -I "$AIDE" compose "$ESSAI/compose-brut.json" "$ESSAI/compose-essai.json" "$ESSAI" "$PROJET" "$RESEAU" "$PONT"
chown -R 985:966 "$F"   # dossiers factices au nom de media (comme /srv/media/mobile/hls et /run/media-assistant sur la vraie machine)
for im in $(python3 -I -c 'import json,sys; [print(s["image"]) for s in json.load(open(sys.argv[1]))["services"].values()]' "$ESSAI/compose-essai.json" | sort -u); do
  docker image inspect "$im" >/dev/null 2>&1 || echo "    image absente localement (à tirer ou reconstruire sur une machine neuve) : $im"
done

etape "5/8 démarrage de la copie ($PROJET)"
t_d=$(date +%s)
"${DC[@]}" up -d --wait --wait-timeout 420 2>&1 | grep -vE '^\s*$' | tail -25 || echo "    (up --wait a signalé un problème : détail ci-dessous)"
etape "    démarrage : $(( $(date +%s) - t_d )) s"
docker ps -a --filter "label=com.docker.compose.project=$PROJET" --format '    {{.Names}}  {{.Status}}  ports={{.Ports}}' | sort
docker ps --filter "label=com.docker.compose.project=$PROJET" --format '{{.Ports}}' | grep -q -- '->' && { echo "ÉCHEC : un port est publié" >&2; exit 1; }
for i in $(seq 1 30); do   # Radarr/Sonarr/Prowlarr : migrations de base et API prêtes
  ok=1; for s in radarr sonarr prowlarr; do docker exec "$PROJET-$s" curl -fsS -o /dev/null "http://127.0.0.1:$(case $s in radarr) echo 7878;; sonarr) echo 8989;; prowlarr) echo 9696;; esac)/ping" 2>/dev/null || ok=0; done
  [[ $ok == 1 ]] && break; sleep 10
done

etape "6/8 chiffres de la copie et isolement réseau"
python3 -I "$AIDE" mesurer essai "$P" "$OUT/essai.json" "$PROJET"
docker run --rm --network "$PROJET-net" --pull never --cap-drop ALL --read-only --memory 64m --label media.essai=restauration --name "$PROJET-isolement" \
  python:3.13.11-alpine3.23@sha256:2f607129b1b915a949320bf0c4831a73d1c1b1be663c2b1d8c93aa35a5f44a95 python3 -I -c '
import socket
for h, p in (("1.1.1.1", 443), ("ntfy.sh", 443), ("api.themoviedb.org", 443)):
    try:
        socket.create_connection((h, p), timeout=4).close(); print("    FUITE : %s:%d joignable" % (h, p))
    except Exception as e:
        print("    isolé : %s:%d -> %s" % (h, p, type(e).__name__))
' | tee "$OUT/isolement.txt"
grep -q FUITE "$OUT/isolement.txt" && { echo "ÉCHEC : la copie n'est pas isolée" >&2; exit 1; }
for s in $(docker ps -a --filter "label=com.docker.compose.project=$PROJET" --format '{{.Names}}' | sort); do   # erreurs au démarrage : nombre seulement (journaux jamais recopiés : ils peuvent contenir des clés)
  printf '    %-28s erreurs/exceptions dans le journal : %s\n' "$s" "$(docker logs "$s" 2>&1 | grep -ciE 'error|exception|fatal' || true)"
done

etape "7/8 comparaison pile réelle / copie restaurée"
rc=0; python3 -I "$AIDE" comparer "$OUT/reel.json" "$OUT/essai.json" || rc=1

if [[ $GARDER == --garder ]]; then
  etape "8/8 copie LAISSÉE démarrée (--garder) : $0 --nettoyer quand fini"
else
  trap - EXIT
  etape "8/8 nettoyage"; nettoyer || rc=1
fi
reel_etat > "$OUT/reel-apres.txt"
if cmp -s "$OUT/reel-avant.txt" "$OUT/reel-apres.txt"; then etape "pile réelle : INCHANGÉE ($(wc -l < "$OUT/reel-apres.txt") conteneurs, mêmes Id, mêmes heures de démarrage, mêmes compteurs de redémarrage)"
else echo "ATTENTION : la pile réelle a changé pendant l'essai (peut venir d'un autre chantier) :"; diff "$OUT/reel-avant.txt" "$OUT/reel-apres.txt" | sed 's/^/    /'; rc=1; fi
etape "VERDICT : $([[ $rc == 0 ]] && echo OK || echo 'ÉCARTS (voir ci-dessus)') ; durée totale $(( $(date +%s) - t0 )) s ; rapport $OUT/rapport.txt"
exit $rc
