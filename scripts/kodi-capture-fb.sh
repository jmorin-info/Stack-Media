#!/usr/bin/env bash
# kodi-capture-fb.sh : capture d'écran de l'AM6B+ par lecture du framebuffer OSD (/dev/fb0), EN LECTURE SEULE.
# (revue du 18/12/2026, constat « captures Kodi noires »)
#
# Pourquoi : l'action Kodi « screenshot » / TakeScreenshot rend par intermittence un PNG noir de 10 612 o
#   (écran statique, rien à redessiner) ; la lecture de /dev/fb0 donne toujours l'image affichée.
#   Utiliser ce script à la place de « dispo-kodi.sh --capture » pour les audits.
#
# Modes :
#   --simuler        rien sur la box (aucun SSH) : contrôles locaux + essai de conversion sur données synthétiques
#   --capturer NOM   SSH en lecture seule : vérifie hostname + os-release CoreELEC, lit la géométrie de fb0,
#                    head -c <taille> /dev/fb0, conversion BGRA -> PNG sur la station
#                    -> plan/am6b/captures/revue-<AAAAMMJJ>/NOM.png (le vidage brut n'est pas conservé)
#   (pas de --retour : le script n'écrit rien sur la box ; pour annuler, supprimer le PNG produit sur la station)
#
# Ce que le script NE fait PAS : aucune commande CEC, aucun JSON-RPC, aucun kodi-send, aucune lecture lancée,
#   aucune écriture sur la box (pas de verrou KODI-VERROU nécessaire). TV éteinte (hpd_state=0) : Kodi est en
#   repli 720p et l'OSD peut être vide ; le script le signale (code 4) sans rien tenter.
# Secrets : COREELEC_HOST / COREELEC_PASSWORD lus dans secrets/media.env, jamais affichés ; le mot de passe
#   transite par un fichier temporaire 600 (sshpass -f, sinon SSH_ASKPASS), supprimé à la sortie.
set -euo pipefail
umask 077

PILE=/srv/media-stack
OUTILS=$PILE/scripts/kodi-fb-outils.py
SECRETS=$PILE/secrets
DEST=${KODI_CAPTURE_DEST:-$PILE/plan/am6b/captures/revue-$(date +%Y%m%d)}   # KODI_CAPTURE_DEST : chien de garde « écran noir » (PNG jetable en /dev/shm)

usage() { echo "usage : $0 --simuler | --capturer NOM" >&2; exit 2; }
die()   { printf 'ERREUR : %s\n' "$*" >&2; exit 1; }
sec()   { grep -m1 "^$1=" "$SECRETS/$2" 2>/dev/null | cut -d= -f2- || true; }   # à rediriger, jamais afficher

MODE=${1:-}; NOM=${2:-}
case $MODE in
  --simuler) [[ $# == 1 ]] || usage ;;
  --capturer) [[ $# == 2 && $NOM =~ ^[A-Za-z0-9._-]+$ ]] || usage ;;
  *) usage ;;
esac

TMP=$(mktemp -d "/dev/shm/kodi-fb.XXXXXX" 2>/dev/null || mktemp -d)
nettoyer() { local rc=$?; [[ -n ${SSHOPT+x} ]] && ssh "${SSHOPT[@]}" -O exit "root@$H" >/dev/null 2>&1 || true; rm -rf "$TMP"; exit $rc; }
trap nettoyer EXIT

for t in python3 ssh; do command -v "$t" >/dev/null || die "outil manquant : $t"; done
python3 -I -c 'import PIL' 2>/dev/null || die "Pillow absent de python3"
for k in COREELEC_HOST COREELEC_PASSWORD; do [[ -n $(sec "$k" media.env) ]] || die "secret manquant : $k (media.env)"; done
H=$(sec COREELEC_HOST media.env)

if [[ $MODE == --simuler ]]; then
  echo "== Simulation (aucun accès à la box)"
  echo "  secrets présents (noms seulement) : COREELEC_HOST COREELEC_PASSWORD ; box : root@$H"
  python3 -I "$OUTILS" essai
  echo "  --capturer NOM ferait, en lecture seule : hostname ; cat /etc/os-release ;"
  echo "    cat /sys/class/graphics/fb0/{virtual_size,bits_per_pixel,stride,pan} /sys/class/amhdmitx/amhdmitx0/hpd_state ;"
  echo "    head -c <stride x hauteur virtuelle> /dev/fb0  -> $DEST/NOM.png"
  exit 0
fi

# ------------------------------------------------------------------ SSH en lecture seule
sec COREELEC_PASSWORD media.env | tr -d '\n' > "$TMP/pw"; chmod 600 "$TMP/pw"
if command -v sshpass >/dev/null; then AUTH=(sshpass -f "$TMP/pw")
else printf "#!/bin/sh\ncat '%s'\n" "$TMP/pw" > "$TMP/askpass"; chmod 700 "$TMP/askpass"
     AUTH=(env SSH_ASKPASS="$TMP/askpass" SSH_ASKPASS_REQUIRE=force); fi
mkdir -p "$PILE/config/kodi-ssh"; chmod 700 "$PILE/config/kodi-ssh"
SSHOPT=(-o ControlMaster=auto -o "ControlPath=$TMP/cm" -o ControlPersist=120 -o ConnectTimeout=8
        -o StrictHostKeyChecking=accept-new -o "UserKnownHostsFile=$PILE/config/kodi-ssh/known_hosts"
        -o PubkeyAuthentication=no -o PreferredAuthentications=password,keyboard-interactive
        -o NumberOfPasswordPrompts=1 -o LogLevel=ERROR)
rssh() { "${AUTH[@]}" ssh "${SSHOPT[@]}" "root@$H" "$1" </dev/null; }

echo "== Contrôle de la cible ($H)"
[[ $(rssh hostname) == CoreELEC ]] || die "hostname inattendu : arrêt"
rssh 'cat /etc/os-release' | grep -qi '^NAME=.*CoreELEC' || die "l'hôte n'est pas une CoreELEC : arrêt"
echo "  CoreELEC confirmé"

G=$(rssh 'f=/sys/class/graphics/fb0; echo "$(cat $f/virtual_size) $(cat $f/bits_per_pixel) $(cat $f/stride) $(cat $f/pan 2>/dev/null || echo -,auto) $(cat /sys/class/amhdmitx/amhdmitx0/hpd_state 2>/dev/null || echo ?)"')
read -r VS BPP STRIDE PAN HPD <<<"$G"
LARG=${VS%,*}; HVIRT=${VS#*,}; YOFF=${PAN#*,}
[[ $LARG =~ ^[0-9]+$ && $HVIRT =~ ^[0-9]+$ && $STRIDE =~ ^[0-9]+$ ]] || die "géométrie fb0 illisible : $G"
[[ $BPP == 32 ]] || die "fb0 en $BPP bpp : seul 32 bpp (BGRA) est géré"
[[ $YOFF =~ ^[0-9]+$ ]] || YOFF=auto
N=$((STRIDE * HVIRT))
echo "  fb0 : ${LARG}x${HVIRT}, ${BPP} bpp, stride $STRIDE, pan y=$YOFF, TV hpd_state=$HPD, lecture de $N o"
[[ $HPD == 1 ]] || echo "  attention : TV éteinte ou non détectée, l'image risque d'être vide"

# Verrou fb0 (incident du 22/12, plan/am6b/INCIDENT-BOX-20261222.md) : deux lectures simultanées de /dev/fb0
# peuvent bloquer le noyau 4.9 de la box (double vunmap, soft lockup). Une seule lecture à la fois :
# verrou station (toutes les captures passent par ce script) + verrou box (flock -n, BusyBox sans -w).
exec 9>/run/lock/kodi-fb0.lock
flock -w 150 9 || die "une autre capture de la box est en cours depuis plus de 150 s : abandon"
ok_fb=0
for essai in 1 2 3 4 5 6 7 8 9 10; do
  if rssh "flock -n /tmp/fb0.lock head -c $N /dev/fb0" > "$TMP/fb.raw" && [[ $(stat -c %s "$TMP/fb.raw") -eq $N ]]; then ok_fb=1; break; fi
  sleep 3
done
flock -u 9
[[ $ok_fb == 1 ]] || die "lecture de fb0 impossible (verrou de la box occupé ou lecture incomplète) : abandon"
mkdir -p "$DEST"
set +e; python3 -I "$OUTILS" convertir "$TMP/fb.raw" "$LARG" "$HVIRT" "$STRIDE" "$YOFF" "$DEST/$NOM.png"; rc=$?; set -e
case $rc in
  0) echo "capture : $DEST/$NOM.png" ;;
  4) echo "capture noire (OSD vide : TV éteinte, lecture vidéo plein écran ou économiseur) : $DEST/$NOM.png" ;;
  *) die "conversion impossible (code $rc)" ;;
esac
exit "$rc"
