#!/usr/bin/env bash
# Sauvegarde des configurations de la pile média (Radarr, Sonarr, Prowlarr, Bazarr, Decypharr, Recyclarr, Cleanuparr, Homepage, Samba)
# + compose.yaml, .env, GUIDE.md (ajouté le 19/12/2026 : il manquait), .gitignore, secrets/, scripts/, plan/, les unités systemd media-* / prive-* / hors-site-*, et (depuis le 19/12/2026) tout ce qui ne se reconstruit
#   pas tout seul hors de config/ : état de la Séance (seance.json, historique.json, .precedent.json, sélection du dossier de semaine, sources du jour),
#   relais de l'assistant (/usr/local/lib/media-assistant), outils/box (scripts de pilotage de la box), sauvegardes/tv-lg-* (réglages TV relevés), fstab, nftables.
#   Déjà couverts par config/ (rsync + .backup) : journal de visionnage (config/demandes/data/visionnage/*.jsonl), Ma liste (config/demandes/data/ma-liste.json,
#   config/maliste-etat.json), goûts (gouts.db, gouts-reglages.json), Garder et état des demandes (etat.db), signalements de repères (demandes/data/reperes.db),
#   base des repères de génériques (config/reperes/reperes.db : plusieurs nuits de calcul), collections, intégrité, quota.json, pistes audio, secrets/tv-lg-c4.json.
#   Depuis le 22/12/2026 (restauration-essai-20261222) : /etc/logrotate.d/media-pile, /etc/crypttab, règles udev 99-prive-*, petits états /var/lib/media-*/ (1er niveau),
#   et dans MANIFESTE.txt : activation des unités, images locales, paquets, pip freeze des venv d'outils, modèle de l'assistant, redirections Tailscale.
#   NON sauvegardés (se régénèrent ou se retéléchargent) : clips et démos de la Séance (/srv/media/library/seance/{clips,20*-S*}, ~9 Go ; les démos sont des fichiers DÉPOSÉS à la main, leur provenance
#   (liens Mega / Google Drive) est sauvegardée dans clips/demos/provenance.json ; scripts/seance-demos.py les cherche, seance-semaine.py fait les bandes-annonces), cache/, outils/venv-*, outils/bin/dovi_tool (somme gardée), MediaCover, Definitions, caches.
#   --simuler            : n'écrit rien ; liste ce qui serait archivé (bases SQLite, taille estimée)
#   --appliquer          : crée DEST/media-config-AAAAMMJJ-HHMMSS.tar.zst (600) + .sha256, vérifie, applique la rétention,
#                          puis COPIE l'archive et sa somme vers DEST2 (disque système NVMe, disque physique différent du pool)
#   --verifier [archive] : contrôle une archive (défaut : la plus récente de CHAQUE destination) : zstd -t, liste, bases SQLite (integrity_check)
# Deux copies : DEST = pool mergerfs (/srv/media/library/.sauvegardes-config) ; DEST2 = /var/lib/media-sauvegardes (NVMe système), 700/600, rétention identique.
# MODE DÉGRADÉ (pool non monté) : plus d'abandon ; l'archive est écrite directement dans DEST2 (rien n'est créé sur le point de montage vide du pool),
#   un avertissement est écrit et la sortie reste 0. Au prochain passage avec pool monté, les archives manquantes d'un côté sont recopiées de l'autre.
# Bases SQLite : "sqlite3 .backup" (copie cohérente à chaud ; /srv/media-stack est en 700 root, donc exécuté en root, et les
# éventuels -wal/-shm créés sont remis au propriétaire de la base). Autres bases (Decypharr, format non SQLite) : copie directe (petites, peu écrites).
# L'archive CONTIENT DES SECRETS (clés API, secrets/ sauf ssd-prive*, rclone.conf, rclone-crypt*, disque-proche*) : dossier 700, archive 600, jamais affichés.
# CHIFFREMENT (22/12/2026, audit M-8) : les archives créées depuis cette date sont media-config-AAAAMMJJ-HHMMSS.tar.zst.gpg (tar, zstd, puis gpg --symmetric AES256).
#   Clé = secrets/sauvegarde-config.cle (600, hors git, EXCLUE de l'archive : sinon la clé serait enfermée dans ce qu'elle protège ; en garder une copie hors de la station).
#   Pour lire : gpg --batch --pinentry-mode loopback --passphrase-file secrets/sauvegarde-config.cle -d ARCHIVE.gpg | tar --zstd -xpf - -C DOSSIER
#   Les anciennes archives en clair (media-config-*.tar.zst) sont gardées telles quelles (lues et vérifiées comme avant) ; plus aucune n'est créée.
# Variables : MEDIA_SAUV_POOL, MEDIA_SAUV_DEST, MEDIA_SAUV_DEST2, MEDIA_SAUV_RETENTION (défaut 14)
set -euo pipefail
PILE=/srv/media-stack
POOL=${MEDIA_SAUV_POOL:-/srv/media/library}
DEST=${MEDIA_SAUV_DEST:-$POOL/.sauvegardes-config}
DEST2=${MEDIA_SAUV_DEST2:-/var/lib/media-sauvegardes}
KEEP=${MEDIA_SAUV_RETENTION:-14}
CLE=${MEDIA_SAUV_CLE:-$PILE/secrets/sauvegarde-config.cle}
MODE=${1:-}; ARG=${2:-}
case "$MODE" in --simuler|--appliquer|--verifier) ;; *) echo "usage : $0 --simuler|--appliquer|--verifier [archive]" >&2; exit 2;; esac

# caches, journaux et données régénérables (exclus de config/) ; patterns rsync relatifs à config/
EXCL=(
  --exclude='MediaCover/' --exclude='Sentry/' --exclude='logs/' --exclude='log/' --exclude='cache/'
  --exclude='logs.db*' --exclude='*.log' --exclude='*.pid' --exclude='msg.sock/' --exclude='*.sock' --exclude='*.lock' --exclude='*-wal' --exclude='*-shm'
  --exclude='/recyclarr/resources/'   # clones git des guides TRaSH (73 Mo), re-téléchargés par Recyclarr
  --exclude='/prowlarr/Definitions/'  # définitions d'indexeurs téléchargées
  --exclude='/bazarr/backup/'         # sauvegardes internes de Bazarr (la base est sauvegardée ici)
  --exclude='/decypharr/rclone/cache/'
  # socle-20261224 (constat 7) : images d'affiches et de fonds de Trailarr (165 Mo, retéléchargées depuis Radarr/Sonarr) et ses
  # sauvegardes internes (21 Mo ; sa base trailarr.db est sauvegardée ici même)
  --exclude='/trailarr/web/' --exclude='/trailarr/backups/'
  # socle-20261224 (constat 3) : lien ABSOLU config/samba/library -> /srv-media (déplacement WD) : refusé par l'essai de restauration
  # (« lien hors arbre », contrôle de sûreté gardé) ; il est recréé par /etc/tmpfiles.d/media-liens-compat.conf (archivé) et listé au manifeste
  --exclude='/samba/library'
  # dv-atmos-station-20261231 : courbes et positions précalculées (≈ 3 Mo par film, refaites par scripts/qualite/lumiere-atmos.py) :
  # données régénérables de la médiathèque, ni dans l'archive de configuration ni, par elle, dans les Releases GitHub de 04:55
  --exclude='/demandes/data/qualite/lumiere-atmos/'
)
# socle-20261224 (constat 7) : captures d'écran des chantiers (plan/**/captures, 800 Mo, incompressibles, hors git) : sorties de l'archive
# chiffrée de nuit ; copie MIROIR sur le pool (autre disque que l'original), ajouts seulement, jamais de suppression : $DEST/captures-plan/
MIROIR_CAPTURES=${MEDIA_SAUV_MIROIR_CAPTURES:-$DEST/captures-plan}
miroir_captures() {   # $1 = -n pour simuler
  pool_ok || { echo "  captures : pool non monté, miroir remis au prochain passage"; return 0; }
  [[ ${1:-} == -n ]] || { mkdir -p "$MIROIR_CAPTURES"; chmod 700 "$MIROIR_CAPTURES"; }
  LC_ALL=C rsync -a ${1:-} --stats --prune-empty-dirs --include='*/' --include='captures/***' --include='**/captures/***' --exclude='*' \
    "$PILE/plan/" "$MIROIR_CAPTURES/plan/" | sed -n 's/^Number of regular files transferred: /  captures copiées vers le miroir : /p; s/^Total transferred file size: /  octets : /p'
}

pool_ok() { mountpoint -q "$POOL"; }

# chiffrement symétrique (clé lue dans un fichier 600, jamais en argument) ; GNUPGHOME jetable pour ne pas toucher à ~/.gnupg
GNUPGHOME=$(mktemp -d /run/media-gnupg.XXXXXX); export GNUPGHOME; chmod 700 "$GNUPGHOME"
fin_gpg() { gpgconf --kill gpg-agent >/dev/null 2>&1 || true; rm -rf "$GNUPGHOME"; }
trap fin_gpg EXIT
gpg_chiffrer() { gpg --batch --yes --quiet --no-tty --pinentry-mode loopback --passphrase-file "$CLE" --symmetric --cipher-algo AES256 --compress-algo none "$@"; }
# flux tar.zst en clair d'une archive (chiffrée .gpg ou ancienne en clair) : le clair ne touche jamais un disque
flux_archive() { if [[ $1 == *.gpg ]]; then gpg --batch --quiet --no-tty --pinentry-mode loopback --passphrase-file "$CLE" --decrypt "$1"; else cat "$1"; fi; }
# archives d'un dossier (chiffrées et anciennes), par ordre chronologique du nom, sans les sommes
lister_archives() { ls -1 "$1"/media-config-*.tar.zst "$1"/media-config-*.tar.zst.gpg 2>/dev/null | sort -t- -k3,3 -k4,4 || true; }

# copie sûre d'une archive (+ somme) de $1 vers le dossier $2 : fichier temporaire, droits 600, somme contrôlée, puis renommage
# environnement-20261225 : seuil d'arrêt d'écriture (Go libres) ; DEST2 est le SSD système de la station (services si-* compris)
MARGE_GO=${MEDIA_SAUV_MARGE_GO:-20}
place_ok() {   # $1 = dossier (ou son parent existant), $2 = octets à écrire ; vrai si, après écriture, il reste au moins MARGE_GO Go
  local d=$1 libre; while [[ ! -d $d ]]; do d=$(dirname "$d"); done
  libre=$(df -B1 --output=avail "$d" 2>/dev/null | tail -1 | tr -d ' ')
  [[ $libre =~ ^[0-9]+$ ]] || return 0          # mesure impossible : pas de refus (comportement d'avant)
  (( libre - ${2:-0} >= MARGE_GO * 1000000000 ))
}
copier_archive() {
  local a=$1 d=$2 n; n=$(basename "$a")
  mkdir -p "$d"; chmod 700 "$d"
  [[ -f $d/$n && -f $d/$n.sha256 ]] && return 0
  place_ok "$d" "$(stat -c %s "$a")" || { echo "ERREUR : copie vers $d refusée : il resterait moins de $MARGE_GO Go libres" >&2; return 1; }
  install -m 600 "$a" "$d/.$n.tmp" && mv "$d/.$n.tmp" "$d/$n"
  install -m 600 "$a.sha256" "$d/$n.sha256"
  (cd "$d" && sha256sum -c --quiet "$n.sha256") || { echo "ERREUR : somme incorrecte après copie vers $d" >&2; rm -f "$d/$n" "$d/$n.sha256"; return 1; }
  echo "  copiée vers $d : $n"
}
# rétention d'un dossier : garde les $KEEP archives les plus récentes
retention() {
  local d=$1 f; local -a old
  mapfile -t old < <(ls -1 "$d"/media-config-*.tar.zst.gpg 2>/dev/null | head -n -"$KEEP")   # seules les archives chiffrées tournent ; les anciennes en clair restent
  for f in "${old[@]}"; do [[ -n $f ]] && { rm -f "$f" "$f.sha256"; echo "  supprimée (rétention, $d) : $(basename "$f")"; }; done
  return 0
}

sqlite_list() {  # fichiers SQLite (par en-tête) sous config/, hors exclusions
  find "$PILE/config" \( -name MediaCover -o -name Sentry -o -name logs -o -name log -o -name cache -o -name resources -o -name Definitions -o -name backup -o -path "$PILE/config/trailarr/backups" -o -path "$PILE/config/trailarr/web" \) -prune -o \
       -type f ! -name 'logs.db' ! -name '*-wal' ! -name '*-shm' -size +99c -print0 |
  while IFS= read -r -d '' f; do [[ $(head -c 15 "$f" 2>/dev/null | tr -d '\0') == "SQLite format 3" ]] && printf '%s\n' "$f" || true; done
}

# Fichiers hors config/ à sauvegarder (chemins absolus existants). Petits, non reconstructibles. Les clips/démos/MKV de la Séance sont exclus.
SEANCE=$POOL/seance
liste_hors_config() {
  local f
  for f in "$SEANCE/seance.json" "$SEANCE/historique.json" "$SEANCE/.precedent.json" "$SEANCE/.travail/candidats.json" "$SEANCE/.travail/sources.json" \
           "$SEANCE"/20*-S*/seance.json "$SEANCE"/clips/demos/{provenance.json,roles.json,catalogue.json,.liens-poses.json,LISEZMOI.txt} /usr/local/lib/media-assistant/* /etc/fstab /etc/nftables.conf /etc/systemd/journald.conf.d/9*.conf /var/lib/media-ssd-usure/historique.csv \
           "$PILE"/outils/box/*.sh "$PILE"/outils/box/*.py "$PILE"/outils/box/*.json "$PILE"/outils/bin/dovi_tool.sha256 \
           "$PILE"/sauvegardes/tv-lg-*/* \
           /etc/logrotate.d/media-pile /etc/crypttab /etc/udev/rules.d/99-prive-*.rules /etc/tmpfiles.d/media-liens-compat.conf /var/lib/media-*/*; do
    # socle-20261224 (constat 3) : déclaration des liens de compatibilité du déplacement vers le WD (/data/library, config/samba/library)
    # 22/12/2026 (restauration-essai-20261222) : rotation des journaux de la pile, crypttab et règles udev du coffre (chemins seulement, aucune clé),
    # petits états des unités (/var/lib/media-*, premier niveau ; ni les archives de media-sauvegardes, ni les rapports d'essai)
    case $f in /var/lib/media-sauvegardes/*|/var/lib/media-restauration-essai/*) continue;; esac
    [[ -f $f ]] && printf '%s\n' "$f"
  done
  # >>> migration-nuc-20261223 : liste complémentaire, pour qu'archive + dépôt suffisent à refaire la pile ailleurs (installation/serveur/migrer.sh).
  # dovi_tool (3,9 Mo, Dolby Vision) : ni publié ni retéléchargeable sans Internet ; états des unités rangés en sous-dossier (preuves de
  # l'écran noir : 0,5 Mo ; le profil de navigateur de media-pwa-garde, plus profond, se recrée seul) ; états de la sauvegarde privée, premier niveau seulement (cible, UUID LUKS : aucune clé,
  # aucun nom de fichier du coffre ; les manifestes de vérification en sous-dossier restent exclus).
  # nuc-v102 : règle udev des disques branchés/retirés (99-media-*.rules, posée le 31/12 ; seule 99-prive-* était prise) et copie installée du
  # relais Lingarr (/usr/local/lib/media-lingarr-relais, lue par l'unité media-lingarr-relais.service ; le dépôt est en 0700, illisible pour son utilisateur)
  for f in /etc/udev/rules.d/99-media-*.rules /usr/local/lib/media-lingarr-relais/*; do [[ -f $f ]] && printf '%s\n' "$f"; done
  for f in "$PILE"/outils/bin/dovi_tool /var/lib/media-*/*/* /var/lib/prive-sauvegarde/*; do
    case $f in /var/lib/media-sauvegardes/*|/var/lib/media-restauration-essai/*|/var/lib/media-migration/*) continue;; esac
    [[ -f $f ]] && printf '%s\n' "$f"
  done
  # <<< migration-nuc-20261223
  return 0
}

verifier() {
  local a=${1:-}
  [[ -f $a ]] || { echo "aucune archive à vérifier" >&2; return 1; }
  echo "vérification de $(basename "$a") ($(du -h "$a" | cut -f1))"
  [[ -f $a.sha256 ]] && (cd "$(dirname "$a")" && sha256sum -c --quiet "$(basename "$a").sha256") && echo "  sha256 : OK"
  flux_archive "$a" | zstd -tq && echo "  zstd -t : OK$([[ $a == *.gpg ]] && echo ' (déchiffrement gpg OK)')"
  local t; t=$(mktemp -d /run/media-verif.XXXXXX); trap 'rm -rf "$t"' RETURN
  flux_archive "$a" | tar --zstd -tf - > "$t/liste.txt"; echo "  entrées : $(wc -l < "$t/liste.txt")"
  grep -Eq '^srv/media-stack/config/radarr/radarr\.db$' "$t/liste.txt" || { echo "  radarr.db absent de l'archive" >&2; return 1; }
  grep -Eq '^srv/media-stack/compose\.yaml$' "$t/liste.txt" || { echo "  compose.yaml absent" >&2; return 1; }
  flux_archive "$a" | tar --zstd -xf - -C "$t" --wildcards 'srv/media-stack/config/*.db' 'srv/media-stack/config/*/*.db' 'srv/media-stack/config/*/*/*.db' 'srv/media-stack/config/*/*/*/*.db' 2>/dev/null || true
  local f bad=0 cnt=0 r
  while IFS= read -r -d '' f; do
    [[ $(head -c 15 "$f" | tr -d '\0') == "SQLite format 3" ]] || continue
    r=$(sqlite3 "$f" 'PRAGMA integrity_check;' 2>&1 | head -1); cnt=$((cnt+1))
    [[ $r == ok ]] || { echo "  integrity_check KO : ${f#$t/} -> $r" >&2; bad=1; }
  done < <(find "$t" -type f -name '*.db' -print0)
  echo "  bases SQLite contrôlées : $cnt (integrity_check)"
  # pièces non reconstructibles (19/12/2026) : bases du portail et repères, relais assistant, état Séance si le pool était monté
  # Autre maison (kit d'installation, kit-publication-20261223) : liste propre lue dans $MEDIA_PIECES_ATTENDUES (défaut plan/pieces-attendues.txt),
  # un chemin de l'archive par ligne (taille minimale facultative après une espace, lue par config-restauration-test.py) ; fichier absent : liste ci-dessous.
  local m pieces=${MEDIA_PIECES_ATTENDUES:-$PILE/plan/pieces-attendues.txt}
  if [[ -f $pieces ]]; then
    while read -r m _; do
      [[ -z $m || $m == \#* ]] && continue
      grep -Fxq -- "$m" "$t/liste.txt" || { echo "  pièce attendue absente : $m" >&2; bad=1; }
    done < "$pieces"
  else
  for m in 'srv/media-stack/config/reperes/reperes\.db' 'srv/media-stack/config/demandes/data/gouts\.db' 'srv/media-stack/config/demandes/data/etat\.db' \
           'srv/media-stack/config/demandes/data/reperes\.db' 'srv/media-stack/config/demandes/data/ma-liste\.json' 'usr/local/lib/media-assistant/media-assistant-relais\.py' \
           'srv/media-stack/secrets/tv-lg-c4\.json' 'etc/systemd/system/media-assistant\.service' 'etc/systemd/journald\.conf\.d/91-ssd-ram\.conf' \
           'etc/systemd/system/media-ata5-veille\.service' 'etc/systemd/system/media-journal-archive\.timer' 'etc/systemd/system/media-garde-devnull\.timer' \
           'etc/systemd/system/media-ssd-usure\.timer' 'etc/systemd/system/media-series-montee\.timer' 'srv/media-stack/scripts/journal-archive\.sh' \
           'etc/systemd/system/media\.slice' 'srv/media-stack/scripts/media-slice\.sh' 'srv/media-stack/scripts/ssd-usure\.sh' 'srv/media-stack/scripts/garde-devnull\.sh'; do
    grep -Eq "^$m\$" "$t/liste.txt" || { echo "  pièce attendue absente : ${m//\\/}" >&2; bad=1; }
  done
  fi
  flux_archive "$a" | tar --zstd -xf - -C "$t" --wildcards 'srv/media-stack/config/demandes/data/*.json' 'srv/media-stack/config/demandes/data/*/*.json' 'srv/media-stack/config/*.json' 2>/dev/null || true
  local nj=0
  while IFS= read -r -d '' f; do
    python3 -I -c 'import json,sys; json.load(open(sys.argv[1], encoding="utf-8"))' "$f" 2>/dev/null && nj=$((nj+1)) || { echo "  JSON illisible : ${f#$t/}" >&2; bad=1; }
  done < <(find "$t/srv" -type f -name '*.json' -print0 2>/dev/null)
  echo "  JSON lus : $nj"
  return $bad
}

# >>> nuc-v102-manifeste
# Sections du MANIFESTE utiles à une machine neuve (aucun secret). Appelée chaque nuit : chaque commande externe est bornée à 10 s
# (ufw ou ollama bloqués ne doivent pas retarder la sauvegarde) ; un échec n'arrête rien. Liste BLANCHE des variables d'Ollama :
# réglages de service seulement (ni variables ROCm/HIP propres au matériel, ni jeton, ni variable inconnue).
OLLAMA_CONF=${MEDIA_SAUV_OLLAMA_CONF:-/etc/systemd/system/ollama.service.d}
manifeste_nuc() {
  echo "== pare-feu ufw : règles propres au pont de la pile (l'exception nftables, elle, est posée par media-isolement.sh)"
  timeout 10 ufw status 2>/dev/null | grep -E 'br-media|172\.31\.90' | sed 's/^/  /' || true
  echo "== Ollama (service de la station : réglages du service et noms des modèles, à refaire à la main sur une machine neuve)"
  cat "$OLLAMA_CONF"/*.conf 2>/dev/null | grep -E '^Environment="?OLLAMA_(HOST|MODELS|KEEP_ALIVE|MAX_LOADED_MODELS|NUM_PARALLEL|FLASH_ATTENTION|KV_CACHE_TYPE|CONTEXT_LENGTH|MAX_QUEUE|LOAD_TIMEOUT|VULKAN)=' | sed 's/^/  /' || true
  timeout 10 ollama list 2>/dev/null | awk 'NR>1{print "  modèle " $1}' || true
}
# <<< nuc-v102-manifeste

if [[ $MODE == --verifier ]]; then
  if [[ -n $ARG ]]; then verifier "$ARG"; exit $?; fi
  rc=0; vus=0
  for d in "$DEST" "$DEST2"; do
    a=$(lister_archives "$d" | tail -1)
    if [[ -z $a ]]; then echo "aucune archive dans $d" >&2; [[ $d == "$DEST" ]] && ! pool_ok && continue; rc=1; continue; fi
    echo "== $d"; verifier "$a" || rc=1; vus=$((vus+1))
  done
  [[ $vus -gt 0 ]] || rc=1
  exit $rc
fi

if [[ $MODE == --simuler ]]; then
  echo "[simulation] copie 1 (pool) : $DEST (700) ; copie 2 (NVMe) : $DEST2 (700) ; archive : media-config-$(date +%Y%m%d-%H%M%S).tar.zst.gpg (chiffrée AES256, 600 ; clé $CLE) ; rétention : $KEEP"
  pool_ok && echo "[simulation] pool monté : OK (archive créée dans le pool puis copiée sur le NVMe)" || echo "[simulation] ATTENTION : pool non monté : MODE DÉGRADÉ, l'archive serait écrite seulement dans $DEST2"
  echo "[simulation] bases SQLite sauvegardées par .backup :"; sqlite_list | sed "s|^$PILE/||; s|^|    |"
  echo "[simulation] taille à copier (config/, hors exclusions) :"
  { LC_ALL=C rsync -an --stats "${EXCL[@]}" "$PILE/config/" /run/ 2>/dev/null || true; } | sed -n "s/^Total file size: /    /p" | head -1
  echo "[simulation] aussi : compose.yaml, .env, secrets/, scripts/, plan/, unités /etc/systemd/system/{media,prive,hors-site}-*"
  echo "[simulation] hors config/ (liste_hors_config) :"; liste_hors_config | sed 's|^|    |'
  echo "[simulation] captures de plan/ (hors archive) : miroir $MIROIR_CAPTURES (ajouts seulement)"; miroir_captures -n
  exit 0
fi

# --- appliquer
exec 9>/run/lock/media-sauvegarde.lock; flock -n 9 || { echo "une sauvegarde est déjà en cours" >&2; exit 1; }
umask 077
[[ -s $CLE ]] || { echo "ERREUR : clé de chiffrement absente ou vide : $CLE (voir GUIDE, « Sauvegarde de configuration chiffrée »)" >&2; exit 1; }
if pool_ok; then PRIM=$DEST; SECOND=$DEST2
else
  PRIM=$DEST2; SECOND=""
  echo "AVERTISSEMENT : $POOL n'est pas monté (pool absent) : MODE DÉGRADÉ, archive écrite seulement dans $DEST2 ; rien n'est créé sur le point de montage vide" >&2
fi
mkdir -p "$PRIM"; chmod 700 "$PRIM"
# environnement-20261225 : copie de travail + archive ≈ 3 fois l'archive précédente ; refus net plutôt que remplir le disque
besoin=$(( 3 * $(stat -c %s "$(ls -1t "$PRIM"/media-config-*.tar.zst* 2>/dev/null | grep -v '\.sha256$' | head -1)" 2>/dev/null || echo 1500000000) ))
place_ok "$PRIM" "$besoin" || { echo "ERREUR : place insuffisante dans $PRIM (il faut ≈ $((besoin / 1000000000)) Go + $MARGE_GO Go de marge) : sauvegarde non faite" >&2; exit 1; }
TS=$(date +%Y%m%d-%H%M%S); OUT="$PRIM/media-config-$TS.tar.zst.gpg"
STAGE=$(mktemp -d "$PRIM/.stage-$TS.XXXXXX"); SCR=$(mktemp -d /run/media-sauv.XXXXXX)
trap 'rm -rf "$STAGE" "$SCR" "$OUT.tmp"; fin_gpg' EXIT
R="$STAGE/srv/media-stack"; mkdir -p "$R" "$STAGE/etc/systemd/system" "$STAGE/usr"

echo "1/5 copie des fichiers de configuration (hors caches/journaux)"
rsync -a --numeric-ids "${EXCL[@]}" "$PILE/config/" "$R/config/"
rsync -a --numeric-ids "$PILE/compose.yaml" "$PILE/.env" "$PILE/GUIDE.md" "$PILE/.gitignore" "$PILE/.gitattributes" "$R/"
rsync -a --numeric-ids --exclude='__pycache__/' "$PILE/scripts/" "$R/scripts/"
rsync -a --numeric-ids --exclude='captures/' "$PILE/plan/" "$R/plan/"   # socle-20261224 : captures -> miroir du pool (miroir_captures)
# Exclus de secrets/ (jamais dans l'archive, même dans une archive 600) : clé/phrase LUKS de la sauvegarde privée (ssd-prive*, utilisées aussi pour le coffre),
# configuration et phrase du chiffrement rclone du hors-site (rclone.conf, rclone-crypt*), clé/phrase du disque chez un proche (disque-proche*).
# Motifs ancrés sur secrets/ : le rclone.conf de Decypharr (config/decypharr/rclone/) reste sauvegardé, il est nécessaire à la restauration de la pile.
rsync -a --numeric-ids --exclude='/ssd-prive*' --exclude='/rclone.conf' --exclude='/rclone-crypt*' --exclude='/disque-proche*' --exclude='/sauvegarde-config.cle' "$PILE/secrets/" "$R/secrets/"
for u in /etc/systemd/system/media-* /etc/systemd/system/media.slice /etc/systemd/system/prive-* /etc/systemd/system/hors-site-*; do   # unités, timers et dossiers .d (OnFailure) ; media-notifier-echec@.service compris
  [[ -e $u ]] && rsync -a "$u" "$STAGE/etc/systemd/system/"
done

# hors config/ : chemins absolus recopiés tels quels sous $STAGE (restauration : tar -xpf archive -C /). Liste = liste_hors_config.
# Les fichiers du pool (Séance) sont lus seulement ; si le pool est absent la Séance est simplement omise (liste vide).
nh=0
while IFS= read -r f; do
  mkdir -p "$STAGE$(dirname "$f")"; cp -p "$f" "$STAGE$f"; nh=$((nh+1))
done < <(liste_hors_config)
echo "    hors config/ : $nh fichiers (Séance, relais assistant, outils/box, réglages TV, fstab, nftables)"

echo "2/5 bases SQLite : sqlite3 .backup (cohérent à chaud) + integrity_check"
n=0
while IFS= read -r src; do
  rel=${src#$PILE/config/}; tmp="$SCR/$n.db"
  sqlite3 "$src" ".timeout 20000" ".backup '$tmp'"
  # si l'appli était arrêtée, sqlite (root) a pu créer -wal/-shm appartenant à root : on les remet au propriétaire de la base
  for x in "$src-wal" "$src-shm"; do [[ -e $x ]] && chown --reference="$src" "$x" && chmod --reference="$src" "$x" || true; done
  r=$(sqlite3 "$tmp" 'PRAGMA integrity_check;' | head -1)
  [[ $r == ok ]] || { echo "ERREUR : integrity_check de $rel : $r" >&2; exit 1; }
  rm -f "$R/config/$rel-wal" "$R/config/$rel-shm"
  mkdir -p "$(dirname "$R/config/$rel")"
  install -m "$(stat -c %a "$src")" -o "$(stat -c %u "$src")" -g "$(stat -c %g "$src")" "$tmp" "$R/config/$rel"
  rm -f "$tmp"; n=$((n+1)); echo "    $rel"
done < <(sqlite_list)

echo "3/5 manifeste"
{ echo "sauvegarde media-stack $TS ; hôte $(hostname)"; echo "images :"; docker compose -p media -f "$PILE/compose.yaml" config --images 2>/dev/null | sort -u | sed 's/^/  /'; } > "$R/MANIFESTE.txt" || true
# 22/12/2026 (restauration-essai-20261222) : ce qu'une machine neuve doit refaire et qu'aucun fichier ne dit (aucun secret ici)
{ echo; echo "== unités : état d'activation (enabled/disabled/static) ; à reproduire avec systemctl enable"
  systemctl list-unit-files --no-legend --no-pager 'media-*' 'media.slice' 'prive-*' 'hors-site-*' 2>/dev/null | awk '{print "  "$1, $2}'
  echo "== images locales (construites ici, absentes des registres) : config/trailers/build/Dockerfile ; media-dovi:1 = même image"
  docker image ls --format '  {{.Repository}}:{{.Tag}} {{.ID}}' 2>/dev/null | grep -E '^  media-' || true
  echo "== paquets de l'hôte utilisés par la pile et ses scripts"
  dpkg-query -W -f='  ${Package} ${Version}\n' docker.io docker-compose-v2 mergerfs cryptsetup rclone sqlite3 smartmontools smbclient zstd gnupg rsync jq curl nftables ffmpeg python3 2>/dev/null || true
  for v in "$PILE"/outils/venv-*; do [[ -x $v/bin/pip ]] && { echo "== $(basename "$v") (pip freeze)"; "$v/bin/pip" freeze 2>/dev/null | sed 's/^/  /'; }; done
  echo "== modèle local de l'assistant (Ollama, service autre-service)"; grep -h '^Environment=.*ASSISTANT_MODELE' /etc/systemd/system/media-assistant.service 2>/dev/null | sed 's/^/  /' || true
  echo "== redirections Tailscale (tailscale serve : à refaire à la main sur une machine neuve)"
  timeout 10 tailscale serve status 2>/dev/null | grep -E '^https|proxy' | sed -E 's/^/  /' || true
  # nuc-v102 : ce qu'une machine neuve doit refaire et qu'aucun fichier d'archive ne porte (aucun secret : réglages de service, noms de modèles, règle de pare-feu)
  manifeste_nuc
  echo "== utilisateur de la pile"; getent passwd media | cut -d: -f1,3,4 | sed 's/^/  /'
  # socle-20261224 (constat 3) : liens de compatibilité (recréés au démarrage par /etc/tmpfiles.d/media-liens-compat.conf, archivé ci-dessus)
  echo "== liens de compatibilité (hôte et Samba) et séries du Trident devenues des liens"
  for l in /data/library "$PILE/config/samba/library" /srv/media/trident/Séries/*; do [[ -L $l ]] && echo "  $l -> $(readlink "$l")"; done
} >> "$R/MANIFESTE.txt" 2>/dev/null || true

echo "4/5 archive tar.zst chiffrée (gpg AES256)"
# migration-nuc-20261223 : « var » manquait ici : les états /var/lib/media-* (listés depuis le 22/12) étaient copiés dans $STAGE mais jamais archivés
tar --numeric-owner -C "$STAGE" -cf - srv etc usr $( [[ -d $STAGE/var ]] && echo var ) | zstd -q -T2 -9 | gpg_chiffrer -o "$OUT.tmp"
mv "$OUT.tmp" "$OUT"; chmod 600 "$OUT"
(cd "$PRIM" && sha256sum "$(basename "$OUT")" > "$(basename "$OUT").sha256"; chmod 600 "$(basename "$OUT").sha256")

echo "5/5 vérification, copie hors pool et rétention ($KEEP)"
verifier "$OUT"
if [[ -n $SECOND ]]; then
  # copie 2 (NVMe) : l'archive du jour, puis rattrapage des archives présentes d'un seul côté (jours en mode dégradé)
  copier_archive "$OUT" "$SECOND"
  for a in $(ls -1 "$PRIM"/media-config-*.tar.zst.gpg | tail -n "$KEEP"); do copier_archive "$a" "$SECOND" || true; done
  for a in $(ls -1 "$SECOND"/media-config-*.tar.zst.gpg | tail -n "$KEEP"); do copier_archive "$a" "$PRIM" || true; done
  verifier "$SECOND/$(basename "$OUT")"
  retention "$SECOND"
fi
retention "$PRIM"
miroir_captures || echo "AVERTISSEMENT : miroir des captures non fait (archive de nuit faite)" >&2
echo "OK : $OUT ($(du -h "$OUT" | cut -f1)) ; archives conservées : $(lister_archives "$PRIM" | wc -l) dans $PRIM$([[ -n $SECOND ]] && echo ", $(lister_archives "$SECOND" | wc -l) dans $SECOND")"
