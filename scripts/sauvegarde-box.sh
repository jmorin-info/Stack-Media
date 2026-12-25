#!/usr/bin/env bash
# sauvegarde-box.sh : sauvegarde hebdomadaire de la box AM6B+ (CoreELEC 21.3 / Kodi 21), côté station, LECTURE SEULE côté box.
#
#   sauvegarde-box.sh --simuler                   contrôles + volumes à archiver (lecture SSH seule) ; rien n'est écrit nulle part
#   sauvegarde-box.sh --appliquer [--forcer] [--ignorer-verrou]
#                                                 archive, vérifie, copie, applique la rétention. Sans --forcer : ne fait rien si la dernière
#                                                 réussite a moins de 6 jours (le timer passe aussi toutes les heures pour rattraper une box en veille)
#   sauvegarde-box.sh --verifier [archive]        contrôle une archive (défaut : la plus récente de CHAQUE destination)
#
# Contenu (chemins relatifs à la racine / de la box : storage/… et flash/…, lus par « tar » via SSH, jamais modifiés) :
#   flash/           dtb.img, config.ini, resolution.ini, remote.conf, dovi.ko (partition FAT : nécessaires à une réinstallation de CoreELEC)
#   storage/.kodi/userdata   réglages, bases (MyVideos, Addons, Epg, TV, ViewModes, MyMusic), sources, mots de passe SMB, profils, keymaps, playlists, skins
#                    SANS les miniatures (Thumbnails, Textures*.db : régénérables, 535 Mo) ni les caches de TMDb Helper (119 Mo)
#   storage/.config  autostart.sh, connman_main.conf, unités système (wifi-watch, usb-bibliotheque), samba/iptables/..., modules .ko
#   storage/.cache/connman   réseaux mémorisés (Wi-Fi, Ethernet) : contient la phrase Wi-Fi, jamais affichée
#   storage/.cache/ssh       clés d'hôte SSH de la box (restaurées : la station ne verra pas « host key changed »)
#   + addons-installes.txt (liste id/version des add-ons de .kodi/addons, à titre d'inventaire : les add-ons eux-mêmes se réinstallent)
# Sauvegarde native CoreELEC (Paramètres CoreELEC > Système > Sauvegarde, /storage/backup/ce-*.tar.gz) : elle n'existe QUE dans l'add-on de
#   réglages (service.coreelec.settings, code compilé, sans commande en ligne) ; elle n'est donc pas pilotable d'ici. Son périmètre
#   (.kodi, .config, .cache, .ssh) est couvert par cette sauvegarde, hors miniatures.
# Destinations : DEST = pool /srv/media/library/.sauvegardes-box (700) ; DEST2 = /var/lib/media-sauvegardes/box (NVMe système, autre disque).
#   Archive box-AAAAMMJJ-HHMMSS.tar.zst (600) + .sha256 + .addons.txt ; rétention 8 par destination. Pool absent : seule DEST2 est écrite (avertissement).
# Hors site : le mécanisme actuel (sauvegarde-hors-site.sh, B2 + rclone crypt, ou disque USB chez un proche) ne copie que 3 dossiers privés de Trident
#   (liste fixe) : la box n'y est PAS incluse, voir GUIDE.md (ajout en une ligne une fois le cloud ouvert). Les archives contiennent des secrets
#   (mots de passe SMB/Web de Kodi, phrase Wi-Fi, clés SSH) : ne jamais les sortir de la station en clair.
# Garde-fous : box injoignable (veille) = report silencieux (sortie 0) ; KODI-VERROU présent ou lecture en cours = report (sortie 0) ; cible
#   vérifiée (hostname CoreELEC + os-release) avant lecture ; bases SQLite de l'archive contrôlées (integrity_check), une reprise si incohérence.
# Variables : MEDIA_BOX_DEST, MEDIA_BOX_DEST2, MEDIA_BOX_RETENTION (défaut 8), MEDIA_BOX_ETAT (défaut /var/lib/media-bilan).
set -euo pipefail
umask 077
export LC_ALL=C.UTF-8 PATH=/usr/sbin:/usr/bin:/sbin:/bin:/usr/local/bin

PILE=/srv/media-stack
SECRETS=$PILE/secrets
POOL=/srv/media/library
DEST=${MEDIA_BOX_DEST:-$POOL/.sauvegardes-box}
DEST2=${MEDIA_BOX_DEST2:-/var/lib/media-sauvegardes/box}
KEEP=${MEDIA_BOX_RETENTION:-8}
ETAT=${MEDIA_BOX_ETAT:-/var/lib/media-bilan}
VERROU=$PILE/KODI-VERROU
DUE_JOURS=6
TS=$(date +%Y%m%d-%H%M%S)

MODE=""; ARCH=""; FORCER=0; IGN=0
for a in "$@"; do
  case $a in
    --simuler|--appliquer|--verifier) [[ -z $MODE ]] || { echo "un seul mode" >&2; exit 2; }; MODE=$a ;;
    --forcer) FORCER=1 ;;
    --ignorer-verrou) IGN=1 ;;
    -*) echo "usage : $0 --simuler | --appliquer [--forcer] [--ignorer-verrou] | --verifier [archive]" >&2; exit 2 ;;
    *) ARCH=$a ;;
  esac
done
[[ -n $MODE ]] || { echo "usage : $0 --simuler | --appliquer [--forcer] [--ignorer-verrou] | --verifier [archive]" >&2; exit 2; }
[[ $EUID -eq 0 ]] || { echo "à lancer en root" >&2; exit 1; }

log()  { printf '[%s] %s\n' "$(date '+%d/%m %H:%M:%S')" "$*"; }
die()  { log "ERREUR : $*" >&2; exit 1; }
h()    { numfmt --to=iec --suffix=o "$1" 2>/dev/null || echo "$1 o"; }
sec()  { grep -m1 "^$1=" "$SECRETS/$2" 2>/dev/null | cut -d= -f2- | tr -d '\r\n' || true; }

# ------------------------------------------------------------------ contrôle d'une archive (utilisé par --appliquer et --verifier)
ANCRES=("storage/.kodi/userdata/profiles.xml" "storage/.kodi/userdata/profiles/home/guisettings.xml" "storage/.config/autostart.sh" "storage/.config/connman_main.conf" "flash/config.ini" "flash/dtb.img")
controler() {   # controler <archive> : zstd -t, somme, ancres, bases SQLite (integrity_check) ; code 0 si tout est bon
  local a=$1 liste d n=0 f bad=0 t
  [[ -f $a && -f $a.sha256 ]] || { log "  archive ou somme absente : $a"; return 1; }
  ( cd "$(dirname "$a")" && sha256sum -c --quiet "$(basename "$a").sha256" ) || { log "  somme sha256 INVALIDE"; return 1; }
  zstd -tq "$a" || { log "  zstd -t en échec"; return 1; }
  liste=$(mktemp "/dev/shm/box-liste.XXXXXX"); tar --zstd -tf "$a" > "$liste" 2>/dev/null || { rm -f "$liste"; log "  liste tar illisible"; return 1; }
  for f in "${ANCRES[@]}"; do grep -qxF "$f" "$liste" || { log "  fichier attendu absent de l'archive : $f"; bad=1; }; done
  grep -q '^storage/\.kodi/userdata/profiles/home/Database/MyVideos[0-9]*\.db$' "$liste" || { log "  base MyVideos absente de l'archive"; bad=1; }
  grep -q '^storage/\.cache/connman/' "$liste" || { log "  .cache/connman absent de l'archive"; bad=1; }
  if grep -q '/Thumbnails' "$liste"; then log "  Thumbnails présentes (exclusion inopérante ?)"; bad=1; fi
  n=$(wc -l < "$liste"); rm -f "$liste"
  (( bad == 0 )) || return 1
  d=$(mktemp -d "/dev/shm/box-verif.XXXXXX")
  tar --zstd -xf "$a" -C "$d" --wildcards 'storage/.kodi/userdata/*/Database/*.db' 'storage/.kodi/userdata/Database/*.db' 2>/dev/null || true
  t=$(python3 -I - "$d" <<'PY'
import sqlite3, sys, pathlib
ok = ko = 0
for p in sorted(pathlib.Path(sys.argv[1]).rglob("*.db")):
    try:
        c = sqlite3.connect("file:%s?mode=ro" % p, uri=True)
        r = c.execute("PRAGMA integrity_check").fetchone()[0]
        c.close()
    except Exception as e:
        r = "erreur : %s" % e
    if r == "ok": ok += 1
    else:
        ko += 1; print("KO %s %s" % (p.name, str(r)[:80]), file=sys.stderr)
print("%d %d" % (ok, ko))
PY
  ) || t="0 99"
  rm -rf "$d"
  log "  $n entrées, zstd OK, somme OK, ancres OK, bases SQLite : ${t% *} saines, ${t#* } en défaut"
  [[ ${t#* } == 0 && ${t% *} -ge 1 ]]
}

archives_de() { ls -1 "$1"/box-*.tar.zst 2>/dev/null | sort || true; }

if [[ $MODE == --verifier ]]; then
  rc=0
  if [[ -n $ARCH ]]; then log "contrôle de $ARCH"; controler "$ARCH" || rc=1
  else for d in "$DEST" "$DEST2"; do a=$(archives_de "$d" | tail -1); [[ -n $a ]] || { log "aucune archive dans $d"; continue; }; log "contrôle de $a"; controler "$a" || rc=1; done; fi
  (( rc == 0 )) && log "vérification : OK" || log "vérification : ECHEC"; exit $rc
fi

# ------------------------------------------------------------------ accès à la box
for t in ssh tar zstd sha256sum python3 curl jq; do command -v "$t" >/dev/null || die "outil manquant : $t"; done
TMP=$(mktemp -d /dev/shm/box-sauv.XXXXXX); chmod 700 "$TMP"; trap 'rm -rf "$TMP"' EXIT
sec COREELEC_PASSWORD media.env > "$TMP/pw"; [[ -s $TMP/pw ]] || die "secret manquant : COREELEC_PASSWORD (media.env)"
printf '#!/bin/sh\ncat %s\n' "$TMP/pw" > "$TMP/ap"; chmod 700 "$TMP/ap"
KODI_USER=$(sec KODI_WEB_USER apps.env); KODI_PASS=$(sec KODI_WEB_PASSWORD apps.env)
mkdir -p "$PILE/config/kodi-ssh"; chmod 700 "$PILE/config/kodi-ssh"
H=""
rssh() { SSH_ASKPASS="$TMP/ap" SSH_ASKPASS_REQUIRE=force ssh -o ConnectTimeout=8 -o StrictHostKeyChecking=accept-new \
  -o "UserKnownHostsFile=$PILE/config/kodi-ssh/known_hosts" -o PubkeyAuthentication=no -o PreferredAuthentications=password,keyboard-interactive \
  -o NumberOfPasswordPrompts=1 -o ServerAliveInterval=15 -o LogLevel=ERROR "root@$H" "$@" </dev/null; }
ssh_ok() { timeout 4 bash -c "exec 3<>/dev/tcp/$1/22" 2>/dev/null; }

mkdir -p "$ETAT"; chmod 700 "$ETAT"
exec 9>"$ETAT/.verrou-box"; flock -n 9 || { log "une autre sauvegarde de la box est en cours"; exit 0; }

# due ?
DERN=0; [[ -r $ETAT/box-sauvegarde.etat ]] && DERN=$(grep -m1 '^derniere_reussite=' "$ETAT/box-sauvegarde.etat" | cut -d= -f2- || echo 0); [[ $DERN =~ ^[0-9]+$ ]] || DERN=0
AGE_J=$(( ( $(date +%s) - DERN ) / 86400 ))
if [[ $MODE == --appliquer && $FORCER == 0 && $DERN -gt 0 && $AGE_J -lt $DUE_JOURS ]]; then
  log "dernière sauvegarde il y a $AGE_J j (< $DUE_JOURS j) : rien à faire"; exit 0
fi

for c in "$(sec COREELEC_HOST media.env)" "$(sec COREELEC_HOST_SECOURS media.env)"; do [[ -n $c ]] && ssh_ok "$c" && { H=$c; break; }; done   # secours facultatif (vide par défaut)
if [[ -z $H ]]; then log "box injoignable (en veille ?) : sauvegarde reportée"; exit 0; fi
[[ $(rssh hostname) == CoreELEC ]] || die "l'hôte $H n'est pas la CoreELEC attendue : arrêt (rien lu)"
rssh "grep -qi coreelec /etc/os-release" || die "os-release non CoreELEC : arrêt"
OSV=$(rssh "sed -n 's/^VERSION=\"\(.*\)\"/\1/p' /etc/os-release" | tr -cd 'A-Za-z0-9._-' | cut -c1-80 || true)
log "box $H : hostname et os-release CoreELEC vérifiés ($OSV)"

if [[ $MODE == --appliquer ]]; then
  if [[ $IGN == 0 && -e $VERROU ]]; then log "KODI-VERROU présent ($(cut -c1-60 "$VERROU")) : sauvegarde reportée"; exit 0; fi
  lect=$(printf 'user = "%s:%s"\n' "$KODI_USER" "$KODI_PASS" | curl -s -m 8 -K - -H 'Content-Type: application/json' \
    -d '{"jsonrpc":"2.0","method":"Player.GetActivePlayers","id":1}' "http://$H:8080/jsonrpc" 2>/dev/null | jq -r 'if .result then (.result|length) else "?" end' 2>/dev/null || echo "?")
  if [[ $lect != 0 && $lect != "?" ]]; then log "lecture en cours sur la box : sauvegarde reportée"; exit 0; fi
fi

# commande distante (busybox) : liste des fichiers = tar avec exclusions des caches régénérables
EXCL=(--exclude '*/Thumbnails' --exclude '*/Textures*.db*' --exclude '*/plugin.video.themoviedb.helper/database_*'
      --exclude '*/plugin.video.themoviedb.helper/blur_v2' --exclude '*/plugin.video.themoviedb.helper/crop_v2'
      --exclude '*/plugin.video.themoviedb.helper/log_*' --exclude '*/weather.openmeteo/cache' --exclude '*.log')
CHEMINS="storage/.kodi/userdata storage/.config storage/.cache/connman storage/.cache/ssh"
# /flash (FAT, lecture seule) : seulement les petits fichiers utiles à une réinstallation (dtb.img, config.ini, resolution.ini, remote.conf, dovi.ko)
FLASH='F=""; for f in config.ini resolution.ini dtb.img remote.conf dovi.ko; do [ -f /flash/$f ] && F="$F flash/$f"; done;'
TAR_DIST="cd / && $FLASH tar -c -f - ${EXCL[*]@Q} $CHEMINS \$F"

if [[ $MODE == --simuler ]]; then
  log "[simulation] lecture seule : rien n'est écrit"
  log "dernière sauvegarde : $([[ $DERN -gt 0 ]] && echo "il y a $AGE_J j" || echo aucune)"
  tot=$(rssh "${TAR_DIST} | wc -c" 2>/dev/null || echo 0)
  log "volume à lire sur la box : $(h "$tot") (avant compression)"
  for d in "$DEST" "$DEST2"; do log "destination $d : $([[ -d $d ]] && echo existante || echo 'à créer') ; libre $(h $(( $(df -k --output=avail "$(dirname "$d")" 2>/dev/null | tail -1) * 1024 )))"; done
  mountpoint -q "$POOL" || log "AVERTISSEMENT : pool non monté, seule la copie NVMe serait écrite"
  log "[simulation] --appliquer : tar via SSH -> zstd -> $DEST (+ copie $DEST2), contrôle, rétention $KEEP"
  exit 0
fi

# ------------------------------------------------------------------ sauvegarde
DESTS=()
if mountpoint -q "$POOL"; then DESTS+=("$DEST"); else log "AVERTISSEMENT : pool $POOL non monté : seule la copie NVMe est écrite"; fi
DESTS+=("$DEST2")
for d in "${DESTS[@]}"; do mkdir -p "$d"; chmod 700 "$d"; done
dispo=$(df -k --output=avail "$DEST2" | tail -1); (( dispo > 1024*1024 )) || die "moins de 1 Go libre sur $DEST2"

NOM=box-$TS
PREM=${DESTS[0]}
fait=0
for essai in 1 2; do
  rm -f "$PREM/$NOM.tar.zst.tmp"
  log "archivage (essai $essai) : $CHEMINS + fichiers /flash (sans miniatures ni caches TMDb)"
  rssh "$TAR_DIST" | zstd -q -3 -T2 -o "$PREM/$NOM.tar.zst.tmp" || { log "flux tar/zstd en échec"; rm -f "$PREM/$NOM.tar.zst.tmp"; sleep 20; continue; }
  chmod 600 "$PREM/$NOM.tar.zst.tmp"; mv -f "$PREM/$NOM.tar.zst.tmp" "$PREM/$NOM.tar.zst"
  ( cd "$PREM" && sha256sum "$NOM.tar.zst" > "$NOM.tar.zst.sha256" ); chmod 600 "$PREM/$NOM.tar.zst.sha256"
  if controler "$PREM/$NOM.tar.zst"; then fait=1; break; fi
  log "contrôle en défaut (base copiée pendant une écriture de Kodi ?) : nouvel essai dans 30 s"
  rm -f "$PREM/$NOM.tar.zst" "$PREM/$NOM.tar.zst.sha256"; sleep 30
done
(( fait == 1 )) || die "sauvegarde non conforme après 2 essais : aucune archive conservée"

# inventaire des add-ons (id + version), à côté de l'archive
rssh 'for d in /storage/.kodi/addons/*/; do n=$(basename "$d"); v=$(sed -n "s/.*<addon[^>]* version=\"\([^\"]*\)\".*/\1/p" "$d/addon.xml" 2>/dev/null | head -1); echo "$n ${v:-?}"; done' > "$PREM/$NOM.addons.txt" || true
chmod 600 "$PREM/$NOM.addons.txt"

# chaine-image-20261225 (P-6, P-7) : build relevé (os-release) + résumé des réglages Dolby Vision lus dans l'archive qu'on vient de prendre
# (aucune requête de plus vers la box) -> box-….build.json à côté de l'archive, config/demandes/data/home-cinema/reglages-dv.json pour la page.
# Sans effet sur la sauvegarde si cela échoue.
python3 -I "$PILE/scripts/reglages-dv-box.py" --appliquer --archive "$PREM/$NOM.tar.zst" --build "${OSV:-inconnu}" \
  | sed 's/^/  réglages DV : /' || log "  réglages DV : résumé non écrit (sans effet sur la sauvegarde)"

# copie vers les autres destinations (écriture temporaire, droits, somme contrôlée)
for d in "${DESTS[@]:1}"; do
  cp -p "$PREM/$NOM.tar.zst" "$d/$NOM.tar.zst.tmp" && chmod 600 "$d/$NOM.tar.zst.tmp" && mv -f "$d/$NOM.tar.zst.tmp" "$d/$NOM.tar.zst"
  cp -p "$PREM/$NOM.tar.zst.sha256" "$PREM/$NOM.addons.txt" "$d/"
  [[ -e $PREM/$NOM.build.json ]] && cp -p "$PREM/$NOM.build.json" "$d/"
  ( cd "$d" && sha256sum -c --quiet "$NOM.tar.zst.sha256" ) || die "copie corrompue vers $d"
  log "copie vers $d : somme vérifiée"
done

# rétention : on garde les $KEEP plus récentes de chaque destination (motif strict box-*.tar.zst et fichiers associés)
for d in "${DESTS[@]}"; do
  mapfile -t anciennes < <(archives_de "$d" | head -n -"$KEEP")
  for a in "${anciennes[@]}"; do [[ -n $a ]] || continue; b=${a%.tar.zst}; rm -f -- "$a" "$a.sha256" "$b.addons.txt" "$b.build.json"; log "rétention : supprimée $(basename "$a") de $d"; done
done

taille=$(stat -c %s "$PREM/$NOM.tar.zst")
f=$(mktemp "$ETAT/.box.XXXXXX"); printf 'derniere_reussite=%s\narchive=%s\ntaille_octets=%s\n' "$(date +%s)" "$NOM.tar.zst" "$taille" > "$f"; chmod 600 "$f"; mv -f "$f" "$ETAT/box-sauvegarde.etat"
log "sauvegarde réussie : $NOM.tar.zst ($(h "$taille")) dans ${DESTS[*]}"
