#!/usr/bin/env bash
# seance-semaine.sh : « Séance de la semaine » (19/12/2026) — compose chaque mercredi 4 à 6 bandes-annonces des sorties (cinéma FR,
# grosses séries), triées selon les goûts (gouts.py), téléchargées en meilleure qualité réelle lisible par l'AM6B+ (VP9/H.264, 2160p/HDR
# quand ils existent), rangées dans /srv/media/library/seance/<AAAA-Sxx>/ (smb://10.0.0.10/media/seance/, HORS sources Kodi : aucune fiche,
# aucun scan), manifeste seance.json (servi par media-demandes : GET /api/seance, page /w/seance), notification ntfy.
#   --simuler            choix des titres + sondage des formats YouTube, AUCUNE écriture (ni fichier, ni manifeste, ni ntfy)
#   --appliquer          compose la séance de la semaine courante (si elle n'existe pas déjà) ; purge > 3 semaines et plafond 5 Go
#   --appliquer --forcer recompose la séance de la semaine courante
#   --retour             retire la dernière séance publiée (fichiers + historique) et remet la précédente comme courante
#   --installer          pose media-seance.service/.timer (mercredi 06:30) depuis scripts/ ; --desinstaller les retire
# Qualité (19/12, retour de jmorin) : sources 4K à haut débit d abord (The Digital Theater), YouTube en 2160p natif seulement, jamais d agrandissement.
# Seul réencodage : fréquence SDR != 23,976 (x265 CRF 14, son copié). Ordre de passage regroupé par mode d affichage.
# Le travail se fait dans un conteneur jetable de l'image media-trailers:actuel (utilisateur media, racine en lecture seule, sans capacités).
# Aucun indexeur, aucune écriture dans Radarr/Sonarr/Kodi. Sauvegarde datée du manifeste et de l'historique avant --appliquer/--retour.
set -euo pipefail
PILE=/srv/media-stack
DOSSIER=/srv/media/library/seance
IMAGE=media-trailers:actuel
SAUV=$PILE/sauvegardes/seance
MODE=${1:-}; OPT=${2:-}
usage() { echo "usage : $0 --simuler | --appliquer [--forcer] | --retour | --installer | --desinstaller" >&2; exit 2; }
case $MODE in --simuler|--retour|--installer|--desinstaller) [[ -z $OPT ]] || usage ;; --appliquer) [[ -z $OPT || $OPT == --forcer ]] || usage ;; *) usage ;; esac

if [[ $MODE == --installer ]]; then
  install -m 644 "$PILE/scripts/media-seance.service" /etc/systemd/system/media-seance.service
  install -m 644 "$PILE/scripts/media-seance.timer" /etc/systemd/system/media-seance.timer
  systemctl daemon-reload && systemctl enable --now media-seance.timer
  systemctl list-timers media-seance.timer --no-pager | head -3
  exit 0
fi
if [[ $MODE == --desinstaller ]]; then
  systemctl disable --now media-seance.timer 2>/dev/null || true
  rm -f /etc/systemd/system/media-seance.service /etc/systemd/system/media-seance.timer
  systemctl daemon-reload; echo "minuterie retirée (les séances déjà composées restent dans $DOSSIER)"
  exit 0
fi

mountpoint -q /srv/media/library || { echo "ERREUR : pool /srv/media/library non monté" >&2; exit 1; }
docker image inspect "$IMAGE" >/dev/null 2>&1 || { echo "ERREUR : image $IMAGE absente" >&2; exit 1; }
if [[ ! -d $DOSSIER ]]; then
  if [[ $MODE == --simuler ]]; then DOSSIER=$(mktemp -d); trap 'rm -rf "$DOSSIER"' EXIT; chmod 777 "$DOSSIER"
  else install -d -o media -g media -m 755 "$DOSSIER"; fi
fi
if [[ $MODE == --appliquer || $MODE == --retour ]]; then
  TS=$(date +%Y%m%d-%H%M%S); mkdir -p "$SAUV/$TS"
  for f in seance.json historique.json .precedent.json; do [[ -f $DOSSIER/$f ]] && cp -a "$DOSSIER/$f" "$SAUV/$TS/"; done
  ls -1 "$DOSSIER" > "$SAUV/$TS/contenu-avant.txt" 2>/dev/null || true
  find "$SAUV" -mindepth 1 -maxdepth 1 -type d -mtime +90 -exec rm -rf {} + 2>/dev/null || true
fi
# gouts.db : copie cohérente (API de sauvegarde SQLite) pour ne jamais lire la base vivante de media-demandes depuis le conteneur
TMPDB=$(mktemp -d /dev/shm/seance.XXXXXX); chmod 755 "$TMPDB"
nettoyer() { rm -rf "$TMPDB"; [[ $MODE == --simuler && $DOSSIER == /tmp/* ]] && rm -rf "$DOSSIER"; return 0; }; trap nettoyer EXIT
python3 -I -c 'import sqlite3,sys; s=sqlite3.connect("file:"+sys.argv[1]+"?mode=ro",uri=True,timeout=30); d=sqlite3.connect(sys.argv[2]); s.backup(d); d.close(); s.close()' \
  "$PILE/config/demandes/data/gouts.db" "$TMPDB/gouts.db"
chmod 644 "$TMPDB/gouts.db"
NOM=media-seance-$$
# I-7 : --init (signaux transmis à python), arrêt du conteneur si l'unité est arrêtée, et un seul passage à la fois (flock)
exec 9>/run/lock/media-seance.lock
flock -n 9 || { echo "ERREUR : une composition de séance est déjà en cours (verrou /run/lock/media-seance.lock)" >&2; exit 1; }
trap 'docker stop -t 10 "$NOM" >/dev/null 2>&1 || true; nettoyer; exit 143' TERM INT
# notifs-20261223 : politique des notifications (lib_commun.POLITIQUE, règle « hebdo ») : la séance est dite par le bilan du matin, pas sur le téléphone
SEANCE_SUJET=$(python3 -I -c 'import sys; sys.path.insert(0, sys.argv[1]); import lib_commun as lc; print(lc.sujet_externe("hebdo") or "")' "$PILE/scripts" 2>/dev/null || true)
conteneur() {   # $1 = mode du script python, $2 = option
  docker run --rm --init --name "$NOM" --network media-net --user 985:966 --read-only --cap-drop ALL --security-opt no-new-privileges \
    --memory 6g --cpus 8 --cpu-shares 128 --tmpfs /tmp:size=1g,mode=1777 \
    --env-file "$PILE/secrets/trailers.env" ${SEANCE_SUJET:+-e NTFY_TOPIC=$SEANCE_SUJET} -e TZ=Europe/Paris -e NTFY_URL=http://ntfy:8080 -e PYTHONDONTWRITEBYTECODE=1 \
    -e SEANCE_WEB="${SEANCE_WEB:-https://station.exemple.ts.net:8484/w/seance}" -e SEANCE_NB="${SEANCE_NB:-5}" -e SEANCE_PLAFOND_GO="${SEANCE_PLAFOND_GO:-24}" -e SEANCE_PRIORITE_4K="${SEANCE_PRIORITE_4K:-1}" -e SEANCE_NTFY="${SEANCE_NTFY:-1}" \
    -e SEANCE_TOTAL_GO="${SEANCE_TOTAL_GO:-40}" -e SEANCE_X265_PRESET="${SEANCE_X265_PRESET:-medium}" -e SEANCE_MAX_REENCODAGES="${SEANCE_MAX_REENCODAGES:-2}" \
    -v "$PILE/config/trailers/app:/app:ro" -v "$PILE/scripts/seance-semaine.py:/seance-semaine.py:ro" -v "$TMPDB/gouts.db:/gouts.db:ro" \
    -v "$DOSSIER:/seance:$([[ $MODE == --simuler ]] && echo ro || echo rw)" \
    "$IMAGE" python3 -I /seance-semaine.py "$1" ${2:+"$2"} &
  wait $!
}
# revue-pm I-1 : seance-sources.py et son Chromium NE TOURNENT PAS en root : utilisateur media, confinement systemd (système en lecture seule, /root et /home masqués,
# secrets de la pile et de la station inaccessibles, aucun accès au réseau local : seul Internet est joignable), sans capacités, mémoire plafonnée.
# Chromium ne peut pas utiliser son propre bac à sable (AppArmor interdit les espaces de noms non privilégiés) : le confinement ci-dessous le remplace.
# Copies exécutées : /opt/media-navigateur/bin (root, lecture seule), navigateur et playwright-core dans /opt/media-navigateur.
sources_confinees() {   # $1 = --simuler | --appliquer
  install -d -m 755 /opt/media-navigateur/bin
  install -m 644 "$PILE/scripts/seance-sources.py" "$PILE/scripts/seance-wetransfer.js" /opt/media-navigateur/bin/
  install -d -o media -g media -m 755 "$DOSSIER/.travail" "$DOSSIER/.travail/sources"
  systemd-run --quiet --wait --pipe --collect --uid=media --gid=media --unit="media-seance-sources-$$" \
    -p ProtectSystem=strict -p ProtectHome=yes -p PrivateTmp=yes -p PrivateDevices=yes -p NoNewPrivileges=yes -p CapabilityBoundingSet= \
    -p ProtectKernelTunables=yes -p ProtectControlGroups=yes -p RestrictSUIDSGID=yes -p MemoryMax=4G -p TasksMax=512 \
    -p ReadWritePaths="$DOSSIER/.travail" -p InaccessiblePaths="$PILE/secrets /etc/autre-service /srv/autre-service-secrets /var/run/docker.sock /run/docker.sock" \
    -p IPAddressDeny="10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 100.64.0.0/10 169.254.0.0/16" -p TimeoutStopSec=30 \
    -E HOME=/tmp -E PLAYWRIGHT_CORE=/opt/media-navigateur/node_modules/playwright-core -E PATH=/usr/local/bin:/usr/bin:/bin \
    python3 -I /opt/media-navigateur/bin/seance-sources.py "$1"
}
if [[ $MODE == --appliquer ]]; then
  # 1) candidats triés par goûts ; 2) sources haute qualité (The Digital Theater, navigateur complet, sur la station) ; 3) composition
  conteneur --candidats
  sources_confinees --appliquer || echo "sources haute qualité : échec (repli YouTube 2160p seulement)"
  chown -R media:media "$DOSSIER/.travail" 2>/dev/null || true
fi
conteneur "$MODE" "$OPT"
