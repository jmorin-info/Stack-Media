#!/usr/bin/env bash
# migrer.sh : DÉMÉNAGE une pile média EXISTANTE (celle de la sauvegarde chiffrée de nuit) vers une nouvelle machine, à l'identique.
# À la différence d'installer.sh (maison NEUVE : profil choisi, clés générées, applications réglées par API), rien n'est inventé :
# tout vient de l'archive (scripts, compose.yaml, .env, secrets, bases, unités systemd, états) ; seul ce qui dépend de la machine
# est adapté (interface réseau, chemins de l'ancienne machine dans les unités, dossiers vides à recréer). Mode d'emploi : ../MIGRATION-NUC.md
#
#   sudo ./migrer.sh --preparer [--simuler] [--images-depuis F.tar | --sans-images]   nouvelle machine, AVANT le jour J, sans aucun secret : paquets, Docker,
#                                                                      utilisateur media (mêmes numéros que l'origine), images
#   sudo ./migrer.sh --simuler   ARCHIVE [options]   contrôles (archive, clé, disques, adresse, images, ports) et plan ; n'écrit rien
#   sudo ./migrer.sh --a-blanc   ARCHIVE [options]   RÉPÉTITION pendant que l'ancienne machine sert encore : restauration complète,
#                                                     démarrage ISOLÉ (aucun conteneur ne sort : ni indexeurs, ni débrideur, ni box, ni ntfy
#                                                     public), ports sur 127.0.0.2 seulement, minuteries posées mais NON activées
#   sudo ./migrer.sh --appliquer ARCHIVE [options]   jour J : restauration, disques, démarrage, contrôle d'équivalence, puis minuteries
#   sudo ./migrer.sh --retour                         arrête et retire la pile posée par ce script (mise de côté, rien n'est effacé ;
#                                                     les disques, Docker et les images ne sont pas touchés)
#   sudo ./migrer.sh --empreinte SORTIE.json          sur l'ANCIENNE machine (lecture seule) : empreinte de la pile en service, à
#                                                     comparer à l'arrivée (--origine)
#   sudo ./migrer.sh --exporter-images SORTIE.tar     sur l'ANCIENNE machine (lecture seule) : images de la pile, pour --images-depuis
#   sudo ./migrer.sh --sommeil [--simuler]           sur l'ANCIENNE machine, jour J : arrête la pile et désactive ses unités (liste gardée),
#                                                     met en commentaire les lignes des disques dans /etc/fstab ; rien n'est supprimé
#   sudo ./migrer.sh --reveil [--simuler]            sur l'ANCIENNE machine (retour arrière) : défait exactement --sommeil
# Options : --cle FICHIER (clé des sauvegardes ; défaut : sauvegarde-config.cle à côté de ce script), --origine EMPREINTE.json,
#           --images-depuis F.tar, --garder-tout (active aussi les minuteries liées au matériel de l'ancienne machine),
#           --nom-tailscale ANCIEN=NOUVEAU (nom de la machine dans Tailscale, s'il change), --sans-disques (jour J sans les disques : refusé sinon)
#           --sans-internet (ESSAI dans une machine isolée : Recyclarr, qui exige Internet, n'empêche pas le démarrage ; jamais le jour J)
# Journal : /var/lib/media-migration/journal/ (aucun secret). Rapports : /var/lib/media-migration/rapports/.
set -euo pipefail
umask 022
export LC_ALL=C.UTF-8 DEBIAN_FRONTEND=noninteractive
KIT=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
DEPOT=$(cd "$KIT/../.." && pwd)
PILE=/srv/media-stack
M=/var/lib/media-migration
AIDE=$KIT/migration.py
MODE=${1:-}; shift || true
ARCHIVE=""; CLE=$KIT/sauvegarde-config.cle; ORIGINE=""; IMAGES=""; GARDER_TOUT=0; NOM_TS=""; SANS_DISQUES=0; SANS_INTERNET=0; SORTIE=""; SIMPREP=0; SANS_IMAGES=0
case "$MODE" in
  --simuler|--a-blanc|--appliquer) [[ ${1:-} == --* || -z ${1:-} ]] && { echo "il manque l'archive : $0 $MODE /chemin/media-config-AAAAMMJJ-HHMMSS.tar.zst.gpg" >&2; exit 2; }
                                  ARCHIVE=$(readlink -f "$1"); shift;;
  --empreinte|--exporter-images) [[ -n ${1:-} ]] || { echo "il manque le fichier de sortie" >&2; exit 2; }; SORTIE=$1; shift;;
  --preparer|--retour|--sommeil|--reveil) ;;
  *) sed -n '2,26p' "$0" >&2; exit 2;;
esac
while (( $# )); do
  case $1 in
    --cle) CLE=$(readlink -f "$2"); shift 2;; --origine) ORIGINE=$(readlink -f "$2"); shift 2;; --images-depuis) IMAGES=$(readlink -f "$2"); shift 2;;
    --garder-tout) GARDER_TOUT=1; shift;; --nom-tailscale) NOM_TS=$2; shift 2;; --sans-disques) SANS_DISQUES=1; shift;; --sans-internet) SANS_INTERNET=1; shift;;
    --simuler) SIMPREP=1; shift;; --sans-images) SANS_IMAGES=1; shift;;
    *) echo "option inconnue : $1" >&2; exit 2;;
  esac
done
[[ $(id -u) == 0 ]] || { echo "À lancer en root : sudo $0 $MODE ..." >&2; exit 2; }

T0=$(date +%s)
mkdir -p -m 700 "$M" "$M/journal" "$M/rapports"
JOURNAL=$M/journal/$(date +%Y%m%d-%H%M%S)-${MODE#--}.log
exec > >(tee -a "$JOURNAL") 2>&1
N=0
etape() { N=$((N+1)); printf '\n[%s +%ss] ==== Étape %02d : %s\n' "$(date +%H:%M:%S)" "$(( $(date +%s) - T0 ))" "$N" "$*"; }
info() { printf '   %s\n' "$*"; }
ok() { printf '   OK      %s\n' "$*"; }
afaire() { printf '   À FAIRE %s\n' "$*"; }
echec() { printf '   ÉCHEC   %s\n\nArrêt à l étape %02d. Rien n a été effacé ; retour : sudo %s --retour. Journal : %s\n' "$*" "$N" "$0" "$JOURNAL"; exit 1; }
trap 'printf "\n   ÉCHEC   erreur inattendue (code %s) ligne %s : %s\n   Journal : %s\n" "$?" "$LINENO" "${BASH_COMMAND:0:160}" "$JOURNAL"' ERR
set -E
dc() { (cd "$PILE" && docker compose -p media -f "$PILE/compose.yaml" "$@"); }
lent() { ionice -c3 nice -n 10 "$@"; }
# >>> nuc-v102-fonctions (essayées hors de ce script : tests/test-nuc-pret.py extrait cette région avec de fausses commandes)
ufw_retirer() {   # $1 = fichier de traces « IP PASSERELLE port N », une règle par ligne ; une trace n'est effacée que si ufw a réussi
  local f=$1 ip gw port; [[ -s $f ]] || return 0
  : > "$f.reste"
  while read -r ip gw _ port; do
    [[ -n $ip ]] || continue
    if ufw --force delete allow in on br-media proto tcp from "$ip" to "$gw" port "$port" >/dev/null 2>&1; then ok "règle ufw retirée : $ip -> $gw:$port"
    else afaire "règle ufw NON retirée : sudo ufw delete allow in on br-media proto tcp from $ip to $gw port $port"; echo "$ip $gw port $port" >> "$f.reste"; fi
  done < "$f"
  if [[ -s $f.reste ]]; then mv "$f.reste" "$f"; else rm -f "$f" "$f.reste"; fi
  return 0
}
rappel_tailscale() {   # $1 = MANIFESTE.txt : commandes « tailscale serve » d'après la section « redirections Tailscale » ; ne fait jamais échouer le script
  [[ -r $1 ]] || { afaire "MANIFESTE.txt illisible ($1) : redirections Tailscale à retrouver sur l'ancienne machine (tailscale serve status)"; return 0; }
  local l; l=$(awk '/^== redirections Tailscale/{e=1;next} /^==/{e=0} e && /https:\/\//{n=split($1,a,":"); p=(n>=3 ? a[n] : "443")} e && /proxy/{print "   tailscale serve --bg --https=" p " " $NF}' "$1" | sort -u) || l=""
  [[ -z $l ]] || printf '   HTTPS du tailnet (à taper ; jamais essayé sur une autre machine) :\n%s\n' "$l"
  return 0
}
# <<< nuc-v102-fonctions
SIM=0; [[ $MODE == --simuler ]] && SIM=1
BLANC=0; [[ $MODE == --a-blanc ]] && BLANC=1
DESACTIVEES=$(python3 -I "$AIDE" desactivees-expres)
exec 8>/run/lock/media-migration.lock; flock -n 8 || { echo "une autre migration est en cours" >&2; exit 1; }

# ------------------------------------------------------------------ ancienne machine : lecture seule
if [[ $MODE == --empreinte ]]; then
  [[ -f $PILE/compose.yaml ]] || { echo "pas de pile ici ($PILE)" >&2; exit 2; }
  etape "empreinte de la pile en service (lecture seule)"
  python3 -I "$AIDE" empreinte "$PILE" "$SORTIE" --vivant; exit 0
fi
if [[ $MODE == --exporter-images ]]; then
  etape "export des images de la pile (lecture seule ; à copier sur la nouvelle machine avec l'archive)"
  # par « dépôt:étiquette » (sans @empreinte : sinon docker load ne remet pas les noms) ; l'empreinte est retrouvée à l'arrivée
  mapfile -t IMS < <(cd "$PILE" && docker compose -p media config --images 2>/dev/null | sed 's/@sha256:.*//' | sort -u)
  for i in media-trailers:actuel media-dovi:1; do docker image inspect "$i" >/dev/null 2>&1 && IMS+=("$i"); done
  info "${#IMS[@]} images"; lent docker save -o "$SORTIE" "${IMS[@]}"; chmod 600 "$SORTIE"
  ok "$SORTIE ($(du -h "$SORTIE" | cut -f1))"; exit 0
fi

# ------------------------------------------------------------------ ancienne machine : mise en sommeil / réveil (jour J et retour arrière)
DISQUES_RE='^[^#][^[:space:]]*[[:space:]]+(/srv/media|/mnt/media|/mnt/prive)[^[:space:]]*[[:space:]]'
if [[ $MODE == --sommeil || $MODE == --reveil ]]; then
  [[ -f $PILE/compose.yaml && ! -f $M/pose-migration.txt ]] || echec "ce mode est pour l'ANCIENNE machine (pile non posée par migrer.sh) : rien n'est fait ici"
  Z=$M/sommeil; mkdir -p -m 700 "$Z"; S=""; (( SIMPREP )) && S="[simulation] "
fi
if [[ $MODE == --sommeil ]]; then
  etape "unités de la pile actives aujourd'hui (liste gardée pour --reveil)"
  [[ -s $Z/unites-actives.txt ]] || systemctl list-unit-files --no-legend --no-pager --state=enabled 'media-*' 'media.slice' 'prive-*' 'hors-site-*' | awk '{print $1}' > "$Z/unites-actives.txt.tmp"
  [[ -s $Z/unites-actives.txt ]] || { (( SIMPREP )) && { L=$Z/unites-actives.txt.tmp; } || { mv "$Z/unites-actives.txt.tmp" "$Z/unites-actives.txt"; L=$Z/unites-actives.txt; }; }
  L=${L:-$Z/unites-actives.txt}; info "$(wc -l < "$L") unités activées (liste : $Z/unites-actives.txt)"
  etape "arrêt : minuteries, puis pile"
  if (( SIMPREP )); then info "${S}systemctl stop 'media-*.timer' 'media-*.path' 'prive-*.timer' 'hors-site-*.timer' ; systemctl stop media-stack media-assistant"
  else systemctl stop 'media-*.timer' 'media-*.path' 'prive-*.timer' 'hors-site-*.timer' 2>/dev/null || true; systemctl stop media-stack.service media-assistant.service 2>/dev/null || true; ok "pile arrêtée"; fi
  etape "désactivation (la pile ne redémarrera pas avec la machine)"
  if (( SIMPREP )); then info "${S}systemctl disable <les $(wc -l < "$L") unités>"; else xargs -r -a "$L" systemctl disable -q 2>/dev/null || true; ok "unités désactivées"; fi
  etape "disques : lignes de /etc/fstab mises en commentaire (la machine redémarrera sans eux)"
  grep -E "$DISQUES_RE" /etc/fstab | sed 's/^/   /' || info "aucune ligne"
  if (( ! SIMPREP )); then [[ -f $Z/fstab.avant-sommeil ]] || cp -p /etc/fstab "$Z/fstab.avant-sommeil"
    sed -i -E "s@($DISQUES_RE)@#sommeil-migration# \1@" /etc/fstab; systemctl daemon-reload; ok "fstab : copie d'avant dans $Z/fstab.avant-sommeil"; fi
  rm -f "$Z/unites-actives.txt.tmp"
  printf '
RÉSULTAT : %s ; rien n a été supprimé (pile, données, unités restent en place). Retour : sudo %s --reveil
' "$( (( SIMPREP )) && echo "SIMULATION, rien n'a changé" || echo 'pile en sommeil')" "$0"; exit 0
fi
if [[ $MODE == --reveil ]]; then
  [[ -s $Z/unites-actives.txt ]] || echec "aucune mise en sommeil enregistrée ($Z/unites-actives.txt)"
  etape "disques : lignes de /etc/fstab rétablies"
  grep '^#sommeil-migration# ' /etc/fstab | sed 's/^#sommeil-migration# /   /' || info "aucune ligne"
  (( SIMPREP )) || { sed -i 's/^#sommeil-migration# //' /etc/fstab; systemctl daemon-reload; mount -a 2>/dev/null 8>&- || afaire "mount -a : un disque manque (rebrancher, puis : sudo mount -a)"; ok "fstab rétabli"; }
  etape "réactivation des $(wc -l < "$Z/unites-actives.txt") unités, puis démarrage"
  if (( SIMPREP )); then info "${S}systemctl enable --now <unités> ; systemctl start media-stack"
  else xargs -r -a "$Z/unites-actives.txt" systemctl enable -q; systemctl start media-stack.service || afaire "media-stack ne démarre pas (disques branchés ? journalctl -u media-stack)"
    grep -E '\.(timer|path)$' "$Z/unites-actives.txt" | xargs -r systemctl start; mv "$Z" "$Z.reveil-$(date +%Y%m%d-%H%M%S)"; ok "pile réveillée"; fi
  exit 0
fi

# ------------------------------------------------------------------ préparer la nouvelle machine (aucun secret)
uid_origine() { sed -n 's/^  media:\([0-9]*\):\([0-9]*\)$/\1 \2/p' "$1" 2>/dev/null | head -1; }
creer_utilisateur() {   # $1 uid $2 gid : mêmes numéros que l'origine (les fichiers restaurés, le disque d'archives et l'image locale les portent)
  local u=$1 g=$2
  if getent passwd media >/dev/null; then
    [[ $(id -u media):$(id -g media) == "$u:$g" ]] && { ok "utilisateur media présent ($u:$g, comme l'origine)"; return 0; }
    echec "l'utilisateur media existe avec $(id -u media):$(id -g media) au lieu de $u:$g (numéros de l'origine, inscrits dans les fichiers et sur le disque d'archives) : le supprimer (userdel media) puis relancer"
  fi
  if getent group "$g" >/dev/null || getent passwd "$u" >/dev/null; then
    echec "le numéro $u (utilisateur) ou $g (groupe) est déjà pris sur cette machine par : $(getent passwd "$u" | cut -d: -f1) $(getent group "$g" | cut -d: -f1). Déplacer CE compte système (usermod -u / groupmod -g vers un numéro libre), jamais l'inverse : les fichiers de la pile et du disque d'archives portent $u:$g"
  fi
  (( SIM || SIMPREP )) && { info "[simulation] groupadd -g $g media ; useradd -r -u $u -g $g media"; return 0; }
  groupadd -r -g "$g" media; useradd -r -u "$u" -g "$g" -M -d /nonexistent -s /usr/sbin/nologin media
  ok "utilisateur media créé ($u:$g)"
}
PAQUETS="ca-certificates curl git jq sqlite3 zstd gnupg rsync openssl python3 python3-venv fuse3 iproute2 procps mergerfs nftables logrotate smartmontools cryptsetup smbclient ffmpeg util-linux"
if [[ $MODE == --preparer ]]; then
  etape "contrôles de la machine"
  . /etc/os-release; ARCH=$(dpkg --print-architecture)
  MEM=$(awk '/MemTotal/ {print int($2/1024)}' /proc/meminfo)
  info "système : $PRETTY_NAME, $ARCH, $(nproc) processeurs, $MEM Mo, $(df -BG --output=avail / | tail -1 | tr -d ' ') libres sur /"
  [[ $ARCH == amd64 || $ARCH == arm64 ]] || echec "architecture $ARCH non prise en charge"
  (( MEM >= 7000 )) || afaire "moins de 8 Go de mémoire ($MEM Mo) : la pile complète de l'origine a des pointes de plusieurs Go (16 Go conseillés)"
  [[ -d $PILE && ! -f $M/pose-migration.txt ]] && echec "$PILE existe déjà et n'a pas été posé par migrer.sh : est-ce l'ANCIENNE machine ? (rien n'est fait ici)"
  etape "paquets"
  manq=(); for p in $PAQUETS; do dpkg -s "$p" >/dev/null 2>&1 || manq+=("$p"); done
  if (( ${#manq[@]} )); then info "à installer : ${manq[*]}"
    (( SIMPREP )) || { apt-get -o DPkg::Lock::Timeout=900 update -qq; apt-get -o DPkg::Lock::Timeout=900 install -y -qq --no-install-recommends "${manq[@]}"; ok "paquets installés"; }
  else ok "paquets présents"; fi
  etape "Docker"
  if command -v docker >/dev/null && docker compose version >/dev/null 2>&1; then ok "Docker $(docker --version | cut -d' ' -f3 | tr -d ,), compose $(docker compose version --short)"
  elif (( SIMPREP )); then info "[simulation] installation de Docker Engine (dépôt officiel download.docker.com)"
  else
    distro=$ID; [[ $distro == raspbian ]] && distro=debian
    install -m 0755 -d /etc/apt/keyrings; curl -fsSL "https://download.docker.com/linux/$distro/gpg" -o /etc/apt/keyrings/docker.asc; chmod a+r /etc/apt/keyrings/docker.asc
    printf 'deb [arch=%s signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/%s %s stable\n' "$ARCH" "$distro" "$VERSION_CODENAME" > /etc/apt/sources.list.d/docker.list
    apt-get -o DPkg::Lock::Timeout=900 update -qq; apt-get -o DPkg::Lock::Timeout=900 install -y -qq docker-ce docker-ce-cli containerd.io docker-compose-plugin
    systemctl enable --now docker >/dev/null; ok "Docker installé : $(docker --version | cut -d, -f1)"
  fi
  # images : le dépôt public porte le même compose.yaml (empreintes épinglées) que l'origine
  etape "utilisateur media"
  creer_utilisateur "${MEDIA_UID:-985}" "${MEDIA_GID:-966}"
  etape "images Docker"
  if [[ -n $IMAGES ]]; then (( SIMPREP )) && info "[simulation] docker load -i $IMAGES" || { lent docker load -q -i "$IMAGES" | tail -3; ok "images chargées depuis $IMAGES"; }; fi
  if (( ! SIMPREP && ! SANS_IMAGES )) && [[ -f $DEPOT/compose.yaml ]]; then
    for i in $(grep -E '^\s+image:' "$DEPOT/compose.yaml" | awk '{print $2}' | sort -u); do
      [[ $i == media-* ]] && continue
      docker image inspect "$i" >/dev/null 2>&1 && continue
      info "téléchargement de $i"; lent docker pull -q "$i" >/dev/null || afaire "image $i non téléchargée (Docker Hub limite les téléchargements : relancer plus tard, ou --images-depuis)"
    done
    ok "images présentes : $(docker images -q | sort -u | wc -l)"
  fi
  printf '\nMachine prête. Suite : sudo %s --simuler /chemin/media-config-....tar.zst.gpg (avec la clé : --cle)\n' "$0"; exit 0
fi

# ------------------------------------------------------------------ retour
if [[ $MODE == --retour ]]; then
  [[ -f $M/pose-migration.txt ]] || { echo "rien à défaire : aucune pile posée par migrer.sh sur cette machine" >&2; exit 1; }
  etape "retour : arrêt et mise de côté de la pile posée par la migration"
  R=$M/retour-$(date +%Y%m%d-%H%M%S); mkdir -m 700 "$R"
  for u in $(systemctl list-units --no-legend --plain 'media-*.timer' 'media-*.path' 'prive-*.timer' 'hors-site-*.timer' | awk '{print $1}'); do systemctl stop "$u" 2>/dev/null || true; done
  systemctl stop media-stack.service 2>/dev/null || true
  [[ -f $PILE/compose.yaml ]] && dc down --timeout 30 >/dev/null 2>&1 || true
  docker ps -aq --filter label=com.docker.compose.project=media | xargs -r docker rm -f >/dev/null
  systemctl stop media-assistant.service media-isolement.service 2>/dev/null || true
  nft delete table inet media_migration_a_blanc 2>/dev/null || true
  findmnt -n /srv/media/debrid/alldebrid >/dev/null 2>&1 && { fusermount3 -uz /srv/media/debrid/alldebrid 2>/dev/null || umount -l /srv/media/debrid/alldebrid || true; }
  while read -r u; do [[ $u == /etc/systemd/system/* && -e $u ]] && { systemctl disable "$(basename "$u")" >/dev/null 2>&1 || true; mkdir -p "$R/unites"; mv "$u" "$R/unites/"; }; done < <(sort -u "$M/unites-posees.txt" 2>/dev/null)
  # nuc-v102 : règle udev des disques, relais Lingarr installé et règle ufw posés par --appliquer (avant : restés en place après --retour)
  while read -r u; do [[ $u == /etc/udev/rules.d/99-media-*.rules && -e $u ]] && { mkdir -p "$R/udev"; mv "$u" "$R/udev/"; udevadm control --reload 2>/dev/null || true; }; done < <(sort -u "$M/unites-posees.txt" 2>/dev/null)
  [[ -d /usr/local/lib/media-lingarr-relais ]] && grep -qx /usr/local/lib/media-lingarr-relais "$M/dossiers-poses.txt" 2>/dev/null && mv /usr/local/lib/media-lingarr-relais "$R/"
  rm -f "$M/dossiers-poses.txt"
  ufw_retirer "$M/ufw-posees.txt"
  [[ -f $M/fstab.avant ]] && { cp -p /etc/fstab "$R/fstab.migration"; cp -p "$M/fstab.avant" /etc/fstab; ok "/etc/fstab d'avant la migration remis"; }
  for b in $(findmnt -rn -o TARGET | grep -E '^/srv/media/(library|trident)$' || true); do
    [[ -f $M/liaisons-a-blanc.txt ]] && grep -qx "$b" "$M/liaisons-a-blanc.txt" && umount "$b" || true; done
  [[ -d /usr/local/lib/media-assistant ]] && mv /usr/local/lib/media-assistant "$R/"
  [[ -f /etc/logrotate.d/media-pile ]] && mv /etc/logrotate.d/media-pile "$R/"
  [[ -d $PILE ]] && mv "$PILE" "$R/media-stack"
  systemctl daemon-reload; systemctl reset-failed 'media-*' 2>/dev/null || true
  mv "$M/pose-migration.txt" "$R/"; rm -f "$M/unites-posees.txt" "$M/liaisons-a-blanc.txt"
  ok "pile mise de côté dans $R (contient des secrets : 700). Disques, Docker et images non touchés. Pour l'effacer : rm -rf $R"
  exit 0
fi

# ------------------------------------------------------------------ simuler / à blanc / appliquer
etape "contrôles : archive, clé, machine"
[[ -f $ARCHIVE ]] || echec "archive introuvable : $ARCHIVE"
[[ -f $CLE ]] || echec "clé des sauvegardes introuvable : $CLE (le fichier sauvegarde-config.cle gardé hors de l'ancienne machine ; --cle FICHIER)"
[[ $(stat -c %a "$CLE") =~ ^[46]00$ ]] || { chmod 600 "$CLE"; info "droits de la clé ramenés à 600"; }
if [[ -f $ARCHIVE.sha256 ]]; then (cd "$(dirname "$ARCHIVE")" && sha256sum -c --quiet "$(basename "$ARCHIVE").sha256") && ok "somme sha256 de l'archive : OK" || echec "somme sha256 de l'archive FAUSSE (copie abîmée ?)"
else afaire "pas de fichier $(basename "$ARCHIVE").sha256 à côté de l'archive : intégrité non vérifiée avant déchiffrement"; fi
command -v docker >/dev/null && docker compose version >/dev/null 2>&1 || echec "Docker absent : lancer d'abord sudo $0 --preparer"
for p in $PAQUETS; do dpkg -s "$p" >/dev/null 2>&1 || echec "paquet $p absent : lancer d'abord sudo $0 --preparer"; done
if [[ -d $PILE && ! -f $M/pose-migration.txt ]]; then
  echec "$PILE existe et n'a pas été posé par migrer.sh : c'est sans doute l'ANCIENNE machine. Rien n'est fait ici"
fi
[[ $(ps -p 1 -o comm=) == systemd ]] || echec "systemd n'est pas actif"
GNUPGHOME=$(mktemp -d /run/media-migration-gpg.XXXXXX); export GNUPGHOME
TMP=$(mktemp -d /run/media-migration.XXXXXX); chmod 700 "$TMP"
nettoyer_tmp() { gpgconf --kill gpg-agent >/dev/null 2>&1 || true; rm -rf "$GNUPGHOME" "$TMP"; }
trap nettoyer_tmp EXIT
flux() { lent gpg --batch --quiet --no-tty --pinentry-mode loopback --passphrase-file "$CLE" --decrypt "$ARCHIVE" | lent zstd -dcq; }
t=$(date +%s)
flux | tar -tf - > "$TMP/liste.txt" || echec "l'archive ne se déchiffre pas avec cette clé (mauvaise clé ou archive abîmée)"
ok "archive déchiffrée et lue ($(wc -l < "$TMP/liste.txt") entrées, $(( $(date +%s) - t )) s) : $(basename "$ARCHIVE")"
for x in srv/media-stack/compose.yaml srv/media-stack/.env srv/media-stack/MANIFESTE.txt srv/media-stack/secrets/apps.env srv/media-stack/config/radarr/radarr.db; do
  grep -qx "$x" "$TMP/liste.txt" || echec "pièce absente de l'archive : $x"; done
flux | tar -xf - -C "$TMP" srv/media-stack/MANIFESTE.txt srv/media-stack/.env srv/media-stack/compose.yaml etc/fstab 2>/dev/null || true
MAN=$TMP/srv/media-stack/MANIFESTE.txt
read -r MU MG < <(uid_origine "$MAN") || true
[[ -n ${MU:-} ]] || { MU=$(sed -n 's/^PUID=//p' "$TMP/srv/media-stack/.env" | tail -1); MG=$(sed -n 's/^PGID=//p' "$TMP/srv/media-stack/.env" | tail -1); }
LAN_ORIGINE=$(sed -n 's/^LAN_IP=//p' "$TMP/srv/media-stack/.env" | tail -1)
info "origine : $(head -1 "$MAN" | sed 's/ ; hôte .*//') ; utilisateur media $MU:$MG ; adresse du serveur $LAN_ORIGINE ; $(python3 -I "$AIDE" unites-manifeste "$MAN" | grep -c ' enabled$') unités activées"
creer_utilisateur "$MU" "$MG"

etape "adresse du serveur"
IFACE=$(ip -4 -o addr show | awk -v ip="$LAN_ORIGINE" '{split($4,a,"/"); if (a[1]==ip) {print $2; exit}}')
if (( BLANC )); then
  LAN=127.0.0.2; ok "répétition : ports publiés sur $LAN seulement (rien n'est visible du réseau de la maison ; l'adresse $LAN_ORIGINE reste à l'ancienne machine)"
elif [[ -n $IFACE ]]; then
  LAN=$LAN_ORIGINE; ok "cette machine porte l'adresse de l'origine ($LAN sur $IFACE) : box, téléphone, certificat et bases restent valables"
  if command -v arping >/dev/null && ! arping -D -q -c 2 -w 3 -I "$IFACE" "$LAN" 2>/dev/null; then echec "une AUTRE machine répond aussi à $LAN : l'ancienne machine a encore l'adresse (voir MIGRATION-NUC.md, étape « reprise de l'adresse »)"; fi
else
  (( SIM )) && { afaire "cette machine n'a pas encore l'adresse $LAN_ORIGINE : la lui donner le jour J (réservation dans la box Internet), sinon --a-blanc seulement"; LAN=$LAN_ORIGINE; } \
    || echec "cette machine n'a pas l'adresse de l'origine ($LAN_ORIGINE). Le jour J, la box Internet doit la lui donner (MIGRATION-NUC.md). Pour une répétition : --a-blanc"
fi

etape "disques (lignes de /etc/fstab de l'origine)"
grep -E '^[^#[:space:]]+[[:space:]]+/(srv/media|mnt/media|mnt/prive)' "$TMP/etc/fstab" > "$TMP/fstab-media" || true
DISQ_OK=1
while read -r src cible type opts _; do
  dispo="absent"
  case $src in UUID=*) [[ -e /dev/disk/by-uuid/${src#UUID=} ]] && dispo="présent";; /dev/mapper/*) [[ $opts == *noauto* ]] && dispo="à la demande";; /*) [[ -d $src ]] && dispo="dossier";; esac
  [[ $type == fuse.mergerfs ]] && dispo="pool (sur $src)"
  info "$(printf '%-28s %-10s %-14s %s' "$cible" "$type" "$dispo" "$src")"
  [[ $dispo == absent && $opts != *noauto* ]] && DISQ_OK=0
done < "$TMP/fstab-media"
if (( ! DISQ_OK )); then
  if (( BLANC )); then info "disques absents (normal pour une répétition : ils sont encore dans l'ancienne machine) : dossiers VIDES liés à leur place, le temps de l'essai"
  elif (( SIM )); then afaire "disque(s) absent(s) : le jour J, les brancher AVANT --appliquer"
  elif (( SANS_DISQUES )); then afaire "disque(s) absent(s) : --sans-disques, la pile démarrera sur des dossiers vides"
  else echec "disque(s) absent(s) (UUID ci-dessus) : brancher le disque d'archives et le disque de la bibliothèque, puis relancer (lsblk -f)"; fi
else ok "disques présents"; fi

etape "images"
mapfile -t IMS < <(grep -E '^\s+image:' "$TMP/srv/media-stack/compose.yaml" | awk '{print $2}' | sort -u)
nommer() {   # image chargée sans son nom (docker load d'une ancienne exportation) : son identifiant EST l'empreinte épinglée -> on lui redonne son nom
  local i=$1 d=${1##*@sha256:}; [[ $i == *@sha256:* ]] || return 1
  docker image inspect "sha256:$d" >/dev/null 2>&1 || return 1
  (( SIM )) || docker tag "sha256:$d" "${i%@sha256:*}"
}
manquantes() { manq=(); for i in "${IMS[@]}"; do docker image inspect "$i" >/dev/null 2>&1 || nommer "$i" || manq+=("$i"); done; }
manquantes
if (( ${#manq[@]} )) && [[ -n $IMAGES ]] && (( ! SIM )); then lent docker load -q -i "$IMAGES" | tail -2; manquantes; fi
if (( ${#manq[@]} )); then
  info "absentes : ${manq[*]}"
  if (( SIM )); then afaire "${#manq[@]} image(s) à obtenir (--preparer en ligne, ou --images-depuis)"
  else
    for i in "${manq[@]}"; do
      if [[ $i == media-* ]]; then continue; fi
      lent docker pull -q "$i" >/dev/null 2>&1 || echec "image $i absente et non téléchargeable (pas d'Internet ? limite de Docker Hub ?) : --images-depuis, ou sudo $0 --preparer"
    done
  fi
else ok "${#IMS[@]} images présentes (mêmes empreintes que l'origine)"; fi

etape "ports"
pris=(); for p in 445 2586 3010 3579 6767 7878 7889 8191 8282 8480 8481 8484 8485 8989 9696 11011; do
  q=$(ss -ltnH "sport = :$p" 2>/dev/null | head -1); [[ -n $q ]] && ! docker ps -q --filter label=com.docker.compose.project=media | grep -q . && pris+=("$p"); done
(( ${#pris[@]} == 0 )) && ok "ports de la pile libres" || echec "ports déjà pris sur cette machine : ${pris[*]} (un autre logiciel ?)"

if (( SIM )); then
  etape "plan (rien n'a été modifié)"
  info "1) arrêt d'une pile posée par une répétition précédente (mise de côté) ; 2) restauration complète de l'archive dans $PILE, /etc/systemd/system,"
  info "   /usr/local/lib, /etc/logrotate.d, états /var/lib/media-* ; 3) lignes de disques ajoutées à /etc/fstab (copie gardée) puis montage ;"
  info "4) adaptations : interface réseau, chemins de l'ancienne machine rendus facultatifs dans les unités, dossiers vides recréés ;"
  info "5) démarrage : media-isolement, media-assistant, media-stack ; 6) contrôle d'équivalence avec l'archive$( [[ -n $ORIGINE ]] && echo " et avec $ORIGINE")"
  info "7) $( (( BLANC )) && echo 'répétition : minuteries posées, NON activées' || echo 'minuteries activées comme sur l origine, sauf :') $(echo $DESACTIVEES)"
  exit 0
fi

# ------------------------------------------------------------------ pose
etape "arrêt d'une répétition précédente (s'il y en a une)"
if [[ -f $M/pose-migration.txt ]]; then
  for u in $(systemctl list-units --no-legend --plain 'media-*.timer' 'media-*.path' 'prive-*.timer' | awk '{print $1}'); do systemctl stop "$u" 2>/dev/null || true; done
  systemctl stop media-stack.service 2>/dev/null || true; [[ -f $PILE/compose.yaml ]] && dc down --timeout 30 >/dev/null 2>&1 || true
  docker ps -aq --filter label=com.docker.compose.project=media | xargs -r docker rm -f >/dev/null
  systemctl stop media-assistant.service 2>/dev/null || true
  findmnt -n /srv/media/debrid/alldebrid >/dev/null 2>&1 && { fusermount3 -uz /srv/media/debrid/alldebrid 2>/dev/null || umount -l /srv/media/debrid/alldebrid || true; }
  if [[ -f $M/liaisons-a-blanc.txt ]]; then while read -r b; do umount "$b" 2>/dev/null || true; done < <(tac "$M/liaisons-a-blanc.txt"); rm -f "$M/liaisons-a-blanc.txt"; fi
  rm -rf "$M/precedente"; mkdir -m 700 "$M/precedente"; mv "$PILE" "$M/precedente/media-stack"
  ok "pile de la répétition précédente arrêtée et mise de côté ($M/precedente, remplacée à chaque passage)"
else ok "aucune"; fi

etape "restauration de l'archive"
t=$(date +%s)
R=$M/racine; rm -rf "$R"; mkdir -m 700 "$R"
flux | lent tar -xpf - -C "$R" --numeric-owner
ok "extraction : $(( $(date +%s) - t )) s, $(du -sh "$R" | cut -f1), $(find "$R" -type f | wc -l) fichiers"
python3 -I "$AIDE" empreinte "$R/srv/media-stack" "$M/rapports/origine-archive.json" --manifeste "$R/srv/media-stack/MANIFESTE.txt"
install -d -m 700 "$PILE"; rsync -a --numeric-ids "$R/srv/media-stack/" "$PILE/"
chmod 700 "$PILE"
: > "$M/unites-posees.txt"
for u in "$R"/etc/systemd/system/*; do
  [[ -e $u ]] || continue; b=$(basename "$u")
  rsync -a "$u" /etc/systemd/system/; echo "/etc/systemd/system/$b" >> "$M/unites-posees.txt"
done
(cd /etc/systemd/system && find $(sed 's#^/etc/systemd/system/##' "$M/unites-posees.txt") -type f) > "$M/fichiers-unites.txt"
[[ -d $R/usr/local/lib/media-assistant ]] && rsync -a "$R/usr/local/lib/media-assistant" /usr/local/lib/
[[ -f $R/etc/logrotate.d/media-pile ]] && install -m 644 "$R/etc/logrotate.d/media-pile" /etc/logrotate.d/media-pile
for f in "$R"/etc/systemd/journald.conf.d/*.conf "$R"/etc/udev/rules.d/99-prive-*.rules; do
  [[ -f $f ]] || continue; d=${f#$R}; [[ -e $d ]] || { install -D -m 644 "$f" "$d"; echo "$d" >> "$M/unites-posees.txt"; }; done
# nuc-v102 : règle udev des disques (99-media-*.rules) : pas pendant la répétition (elle ferait réagir la machine aux disques de l'essai) ;
# copie installée du relais Lingarr : celle de l'archive, sinon (archive d'avant le 01/01/2027) reconstruite depuis scripts/ (le service lit /usr/local/lib)
if (( ! BLANC )); then
  for f in "$R"/etc/udev/rules.d/99-media-*.rules; do [[ -f $f ]] || continue; d=${f#$R}; [[ -e $d ]] || { install -D -m 644 "$f" "$d"; echo "$d" >> "$M/unites-posees.txt"; udevadm control --reload 2>/dev/null || true; }; done
fi
RELAIS_D=/usr/local/lib/media-lingarr-relais; if [[ -d $RELAIS_D ]]; then RELAIS_AVAIT=1; else RELAIS_AVAIT=0; fi   # le retour ne retire ce dossier que s'il a été créé ici
if [[ -f $R/usr/local/lib/media-lingarr-relais/media-lingarr-relais.py ]]; then rsync -a "$R/usr/local/lib/media-lingarr-relais" /usr/local/lib/
elif [[ -f $PILE/scripts/media-lingarr-relais.py && -f /etc/systemd/system/media-lingarr-relais.service ]]; then
  install -D -m 644 "$PILE/scripts/media-lingarr-relais.py" /usr/local/lib/media-lingarr-relais/media-lingarr-relais.py; fi
if [[ -d $RELAIS_D ]] && (( ! RELAIS_AVAIT )); then grep -qx "$RELAIS_D" "$M/dossiers-poses.txt" 2>/dev/null || echo "$RELAIS_D" >> "$M/dossiers-poses.txt"; fi
for d in "$R"/var/lib/media-* "$R"/var/lib/prive-*; do [[ -d $d ]] && rsync -a --numeric-ids "$d" /var/lib/; done
# états de la Séance (sur le disque de la bibliothèque) : le disque fait foi ; la copie de l'archive ne sert que si le fichier manque
SEANCE_A=$R/srv/media/library/seance
mkdir -p "$M/a-fusionner"; for f in crypttab nftables.conf; do [[ -f $R/etc/$f ]] && install -m 600 "$R/etc/$f" "$M/a-fusionner/$f"; done
date '+%F %T' > "$M/pose-migration.txt"; echo "archive $(basename "$ARCHIVE")" >> "$M/pose-migration.txt"
ok "pile, $(wc -l < "$M/fichiers-unites.txt") fichiers d'unités, relais de l'assistant, rotation des journaux, états posés ; à fusionner à la main si utile : $M/a-fusionner (crypttab, nftables.conf de l'origine)"

etape "adaptations à cette machine"
python3 -I "$AIDE" adapter-unites /etc/systemd/system "$M/fichiers-unites.txt" "$TMP/dossiers-rw.txt"
install -d -m 755 /etc/systemd/system/media-stack.service.d
{ echo "# posé par installation/serveur/migrer.sh ($(date '+%F %T')) : interface réseau de CETTE machine"
  echo "[Service]"; echo "Environment=MEDIA_IFACE=${IFACE:-lo}"
  if (( BLANC )); then
    echo "# répétition : adresse locale 127.0.0.2 (ports invisibles du réseau de la maison)"; echo "ExecStartPre=-/usr/sbin/ip addr add 127.0.0.2/8 dev lo"
  fi
  if (( BLANC || SANS_INTERNET )); then
    echo "# essai isolé : Recyclarr ne démarre pas sans Internet (il télécharge les guides) ; l'attente de santé est faite par migrer.sh"
    echo "ExecStart="; echo "ExecStart=/usr/bin/docker compose -p media -f $PILE/compose.yaml up -d"
  fi
} > /etc/systemd/system/media-stack.service.d/50-migration.conf
echo /etc/systemd/system/media-stack.service.d/50-migration.conf >> "$M/unites-posees.txt"
if (( BLANC )); then
  cp -p "$PILE/.env" "$M/env.origine"; sed -i "s/^LAN_IP=.*/LAN_IP=$LAN/" "$PILE/.env"; ip addr add 127.0.0.2/8 dev lo 2>/dev/null || true
  ok "répétition : LAN_IP=$LAN dans .env (l'original est gardé dans $M/env.origine)"
fi
if [[ -n $NOM_TS ]]; then
  ancien=${NOM_TS%%=*}; nouveau=${NOM_TS#*=}
  [[ $ancien =~ ^[a-z0-9.-]+$ && $nouveau =~ ^[a-z0-9.-]+$ ]] || echec "--nom-tailscale ANCIEN=NOUVEAU (noms complets en .ts.net)"
  n=0; for f in $(grep -rIl --exclude-dir=plan --exclude-dir=sauvegardes --exclude-dir=.git -F "$ancien" "$PILE" || true); do sed -i "s/${ancien//./\\.}/$nouveau/g" "$f"; n=$((n+1)); done
  ok "nom Tailscale remplacé dans $n fichier(s) ; refaire « tailscale serve » (liste dans $PILE/MANIFESTE.txt)"
fi
# nuc-v102 : exception ufw du relais Lingarr (conteneur -> passerelle:port), lue dans media-isolement.sh de l'archive ; seulement si ufw est actif et le relais posé
if (( ! BLANC )) && [[ -f /etc/systemd/system/media-lingarr-relais.service ]] && ufw status 2>/dev/null | grep -q '^Status: active\|^État : actif'; then
  UL=$(sed -n 's/^LINGARR_IP="\([0-9.]*\)".*/\1/p' "$PILE/scripts/media-isolement.sh"); UG=$(sed -n 's/^GW="\([0-9.]*\)".*/\1/p' "$PILE/scripts/media-isolement.sh"); UP=$(sed -n 's/^RELAIS_PORT="\([0-9]*\)".*/\1/p' "$PILE/scripts/media-isolement.sh")
  if [[ -n $UL && -n $UG && -n $UP ]]; then
    ufw allow in on br-media proto tcp from "$UL" to "$UG" port "$UP" comment 'migration : relais Lingarr' >/dev/null && { echo "$UL $UG port $UP" >> "$M/ufw-posees.txt"; ok "ufw : $UL -> $UG:$UP sur br-media (retour : --retour)"; } || afaire "règle ufw du relais Lingarr non posée : ufw allow in on br-media proto tcp from $UL to $UG port $UP"
  else afaire "règle ufw du relais Lingarr : adresses illisibles dans media-isolement.sh"; fi
fi
for d in /srv/media/library /srv/media/trident /srv/media/debrid /srv/media/debrid/alldebrid /srv/media/mobile /srv/media/mobile/hls /srv/media/vitrine; do
  [[ -d $d ]] || install -d -m 755 -o "$MU" -g "$MG" "$d"; done
install -d -o "$MU" -g "$MG" -m 755 "$PILE/cache" "$PILE/cache/decypharr" "$PILE/cache/trailers"
if [[ ! -x $PILE/outils/bin/dovi_tool ]]; then
  if [[ -x $R/srv/media-stack/outils/bin/dovi_tool ]]; then ok "dovi_tool restauré"
  else afaire "outils/bin/dovi_tool (Dolby Vision) n'est ni dans l'archive ni dans le dépôt public : le recopier de l'ancienne machine (somme attendue : outils/bin/dovi_tool.sha256)"; fi
fi
grep -q '^== venv-tv-lg' "$PILE/MANIFESTE.txt" 2>/dev/null && [[ ! -x $PILE/outils/venv-tv-lg/bin/python ]] && afaire "outils/venv-tv-lg (pilotage de la TV) à recréer : python3 -m venv $PILE/outils/venv-tv-lg && $PILE/outils/venv-tv-lg/bin/pip install $(sed -n '/== venv-tv-lg/,/==/p' "$PILE/MANIFESTE.txt" | grep -m1 -i bscpylgtv | tr -d ' ')"

etape "disques : lignes de l'origine ajoutées à /etc/fstab, montage"
[[ -f $M/fstab.avant ]] || cp -p /etc/fstab "$M/fstab.avant"
if ! grep -q '^# >>> migration pile média' /etc/fstab; then
  { echo "# >>> migration pile média (migrer.sh, $(date +%F)) : lignes reprises de l'origine ; retour : migrer.sh --retour"; cat "$TMP/fstab-media"; echo "# <<< migration pile média"; } >> /etc/fstab
fi
systemctl daemon-reload
: > "$M/liaisons-a-blanc.txt"
while read -r src cible type opts _; do
  [[ $opts == *noauto* ]] && continue
  mountpoint -q "$cible" && { ok "$cible déjà monté"; continue; }
  install -d -m 755 "$cible"
  # 8>&- : le démon mergerfs (lancé par mount) ne doit pas hériter du verrou de ce script
  if timeout 60 mount "$cible" 2>"$TMP/mount.err" 8>&-; then ok "$cible monté ($type)"
  elif (( BLANC || SANS_DISQUES )); then
    v=$M/vides${cible}; install -d -m 755 -o "$MU" -g "$MG" "$v"; mount --bind "$v" "$cible"; echo "$cible" >> "$M/liaisons-a-blanc.txt"
    info "$cible : disque absent, dossier VIDE lié à sa place pour l'essai ($v)"
  else echec "montage de $cible : $(head -c 300 "$TMP/mount.err")"; fi
done < "$TMP/fstab-media"
for d in /srv/media/library/.cache-debrid /srv/media/library/movies /srv/media/library/tv /srv/media/library/arrivee-disques; do [[ -d $d ]] || install -d -o "$MU" -g "$MG" -m 755 "$d"; done
for d in "/srv/media/trident/Films" "/srv/media/trident/Séries"; do
  [[ -d $d ]] || { if grep -qx /srv/media/trident "$M/liaisons-a-blanc.txt" || ! mountpoint -q /srv/media/trident; then install -d -o "$MU" -g "$MG" -m 750 "$d"; else afaire "$d absent du disque d'archives (non créé)"; fi; }; done
# dossiers cités par les unités (ReadWritePaths=) : créés vides APRÈS les montages ; jamais sur le disque d'archives (il fait foi)
nrw=0
while read -r d; do
  [[ -n $d && ! -e $d ]] || continue
  if [[ $d == /srv/media/trident/* ]] && mountpoint -q /srv/media/trident && ! grep -qx /srv/media/trident "$M/liaisons-a-blanc.txt"; then
    afaire "$d absent du disque d'archives (non créé : ce disque n'est jamais modifié par la migration)"; continue; fi
  if [[ $d == /srv/media/* ]]; then install -d -m 755 -o "$MU" -g "$MG" "$d"; else install -d -m 755 "$d"; fi; nrw=$((nrw+1))
done < "$TMP/dossiers-rw.txt"
info "$nrw dossier(s) cité(s) par les unités créé(s) vides (liste : journal)"
if [[ -d $SEANCE_A ]] && mountpoint -q /srv/media/library; then
  n=0; while IFS= read -r -d '' f; do d=/srv/media/library/seance/${f#$SEANCE_A/}; [[ -e $d ]] || { install -D -m 644 -o "$MU" -g "$MG" "$f" "$d"; n=$((n+1)); }; done < <(find "$SEANCE_A" -type f -print0)
  info "états de la Séance : $n fichier(s) repris de l'archive (absents du disque)"
fi

if (( BLANC )); then
  etape "isolement de la répétition (aucun conteneur ne sort de la machine)"
  nft -f - <<'NFT'
table inet media_migration_a_blanc
delete table inet media_migration_a_blanc
table inet media_migration_a_blanc {
  chain transit {
    type filter hook forward priority -20; policy accept;
    iifname { "br-*", "docker0" } ip daddr != { 127.0.0.0/8, 172.16.0.0/12 } counter drop
    iifname { "br-*", "docker0" } meta nfproto ipv6 counter drop
  }
}
NFT
  ok "table nftables media_migration_a_blanc : tout paquet d'un conteneur vers l'extérieur (Internet, réseau de la maison) est jeté"
fi

etape "démarrage dans l'ordre : isolement, relais de l'assistant, pile"
t=$(date +%s)
systemctl daemon-reload
systemctl reset-failed 'media-*' 2>/dev/null || true
for u in media-isolement.service media-assistant.service; do
  [[ -f /etc/systemd/system/$u ]] || continue
  systemctl start "$u" && ok "$u" || afaire "$u n'a pas démarré (journalctl -u $u)"; done
systemctl start media-stack.service || { dc ps -a --format '   {{.Name}} {{.Status}}' || true; echec "démarrage de la pile (journalctl -u media-stack -n 80)"; }
for i in $(seq 1 60); do ok_=1; for p in 7878 8989 9696; do curl -fsS -o /dev/null "http://127.0.0.1:$p/ping" 2>/dev/null || ok_=0; done; (( ok_ )) && break; sleep 5; done
if (( BLANC || SANS_INTERNET )); then   # attente de santé (sauf Recyclarr, qui exige Internet)
  for i in $(seq 1 60); do
    pas_prets=$(docker ps -a --filter label=com.docker.compose.project=media --format '{{.Names}} {{.Status}}' | grep -v '^media-recyclarr ' | grep -vE '\(healthy\)|^media-diun Up' || true)
    [[ -z $pas_prets ]] && break; sleep 5; done
  [[ -z $pas_prets ]] || afaire "pas encore sains : $(echo "$pas_prets" | tr '\n' ';')"
  info "Recyclarr : $(docker ps -a --filter name=^media-recyclarr$ --format '{{.Status}}') (normal pendant la répétition isolée : il lui faut Internet)"
fi
ok "pile démarrée en $(( $(date +%s) - t )) s : $(docker ps -q --filter label=com.docker.compose.project=media | wc -l) conteneurs en marche, $(docker ps -q --filter label=com.docker.compose.project=media --filter health=unhealthy | wc -l) « unhealthy »"
dc ps -a --format '   {{.Name}}  {{.Status}}' | sort

etape "contrôle d'équivalence"
python3 -I "$AIDE" empreinte "$PILE" "$M/rapports/arrivee.json" --vivant
RC=0; RCA=0; RCO=0; RCU=0
# jour J : les unités sont comparées APRÈS leur activation (plus bas) ; ici, les données seulement
OPT=$( (( BLANC )) && echo --a-blanc || echo --sans-unites)
python3 -I "$AIDE" comparer "$M/rapports/origine-archive.json" "$M/rapports/arrivee.json" --titre-origine archive --titre-arrivee "ici" $OPT | tee "$M/rapports/equivalence-archive.txt" || RCA=1
if [[ -n $ORIGINE ]]; then
  python3 -I "$AIDE" comparer "$ORIGINE" "$M/rapports/arrivee.json" --titre-origine ancienne --titre-arrivee "ici" $OPT | tee "$M/rapports/equivalence-origine.txt" || RCO=1
fi

etape "minuteries"
mapfile -t ACT < <(python3 -I "$AIDE" unites-manifeste "$PILE/MANIFESTE.txt" | awk '$2=="enabled"{print $1}')
if (( BLANC )); then
  ok "répétition : ${#ACT[@]} unités à activer le jour J (posées, NON activées)"
elif (( RCA )); then
  afaire "écarts avec l'archive (ci-dessus) : minuteries NON activées. Corriger, puis relancer --appliquer (ou les activer à la main)"
else
  n=0; for u in "${ACT[@]}"; do
    [[ $u == media-stack.service ]] && { systemctl enable "$u" >/dev/null 2>&1; continue; }
    if (( ! GARDER_TOUT )) && grep -qx "$u" <<< "$DESACTIVEES"; then info "laissée désactivée : $u"; continue; fi
    systemctl enable --now "$u" >/dev/null 2>&1 && n=$((n+1)) || afaire "$u ne s'active pas (systemctl status $u)"
  done
  ok "$n unités activées comme sur l'origine"
  python3 -I "$AIDE" empreinte "$PILE" "$M/rapports/arrivee-minuteries.json" --vivant >/dev/null
  python3 -I "$AIDE" comparer "$M/rapports/origine-archive.json" "$M/rapports/arrivee-minuteries.json" --titre-origine archive --titre-arrivee ici --unites-seulement \
    | tee "$M/rapports/equivalence-unites.txt" || RCU=1
fi
RC=$(( RCA | RCO | RCU ))
if (( RCA || RCU )); then V="ÉCARTS avec l'archive (liste ci-dessus, rapports equivalence-archive.txt / equivalence-unites.txt)"
elif (( RCO )); then V="VERT avec l'archive ; ÉCARTS avec l'empreinte de l'ancienne machine (equivalence-origine.txt) : normal seulement si cette empreinte a été prise longtemps avant ou après la sauvegarde, sinon à regarder"
else V="VERT — pile identique à l'origine (aux différences attendues près)"; fi
if (( ! BLANC )); then
  etape "ce qui reste à faire À LA MAIN (jamais fait par ce script ; détail : MIGRATION-NUC.md, partie 3 bis)"
  [[ -s $M/a-fusionner/crypttab ]] && afaire "coffre : fusionner $M/a-fusionner/crypttab dans /etc/crypttab (mêmes UUID), puis systemctl daemon-reload"
  [[ -s $M/a-fusionner/nftables.conf ]] && afaire "pare-feu : relire $M/a-fusionner/nftables.conf (règles de l'ancienne machine : ne rien copier en bloc)"
  if [[ ! -d /srv/media/vitrine/films && -f $PILE/config/disques.json ]]; then afaire "vitrine des disques : sudo $PILE/scripts/disques-evenements-installer.sh --racine-vitrine --simuler, puis --appliquer (dossiers immuables, jamais créés par la migration)"; fi
  [[ -f /etc/udev/rules.d/99-media-disques.rules ]] && afaire "disques : python3 -I $PILE/scripts/disques-inventaire.py (simulation par défaut, n écrit rien) : l écart avec config/disques.json doit être nul"
  [[ -d $PILE/.git ]] || afaire "historique git : recopier .git de l'ancienne machine (MIGRATION-NUC.md), sinon aucun retour arrière par git"
  command -v tailscale >/dev/null || afaire "Tailscale absent : installer, tailscale up, puis les redirections ci-dessous"
  rappel_tailscale "$PILE/MANIFESTE.txt" || true
  if grep -qs '^  modèle ' "$PILE/MANIFESTE.txt"; then afaire "Ollama : non emporté (service de la station) ; relais Lingarr et traductions laissés désactivés ; réglages et modèles notés dans MANIFESTE.txt, section Ollama"; fi
  true
fi
printf '\nRÉSULTAT : %s ; durée %d min %02d s ; rapports : %s/rapports ; journal : %s\n' "$V" "$(( ($(date +%s)-T0)/60 ))" "$(( ($(date +%s)-T0)%60 ))" "$M" "$JOURNAL"
(( BLANC )) && printf "Répétition : la pile tourne ISOLÉE. Pour l'arrêter : sudo %s --retour (ou relancer --a-blanc / --appliquer avec une archive plus récente)\n" "$0"
exit $RC
