#!/usr/bin/env bash
# kodi-captures-noires.sh : ménage des captures Kodi NOIRES dans /storage/screenshots de l'AM6B+ (revue du 18/12/2026).
# PRÉPARÉ, NON APPLIQUÉ : la suppression se fait sur décision de jmorin.
#
# Candidats : PNG de /storage/screenshots de 10 612 o (noir 1920x1080) ou 5 340 o (noir 720p, TV éteinte).
#   Chaque candidat est rapatrié puis CONTRÔLÉ sur la station (toutes composantes RGB à 0) : un fichier
#   de cette taille qui contient une vraie image n'est jamais retenu.
#
# Modes :
#   --simuler            lecture seule (SSH) : liste les candidats et le résultat du contrôle ; rien n'est écrit sur la box
#   --appliquer          copie datée des fichiers retenus sur la station (+ sha256), puis suppression de CES fichiers
#                        sur la box (contrôle sha256 côté box juste avant), sous KODI-VERROU, hors lecture
#   --retour DOSSIER     remet sur la box les fichiers d'une sauvegarde (DOSSIER = sauvegardes/revue-20261218/captures-noires-<TS>)
#
# Garde-fous : hostname + os-release CoreELEC vérifiés ; KODI-VERROU déjà présent ou Player.GetActivePlayers non vide
#   -> sortie 3 sans rien écrire ; verrou créé seulement pendant l'écriture et supprimé juste après (trap) ;
#   aucune commande CEC, aucun kodi-send, aucune lecture, aucun redémarrage.
# Secrets : media.env (COREELEC_*) et apps.env (KODI_WEB_*) lus sans jamais être affichés.
set -euo pipefail
umask 077

PILE=/srv/media-stack
OUTILS=$PILE/scripts/kodi-fb-outils.py
SECRETS=$PILE/secrets
VERROU=$PILE/KODI-VERROU
SAUV_RACINE=$PILE/sauvegardes/revue-20261218
DOSSIER_BOX=/storage/screenshots
TAILLES_NOIRES="10612 5340"
TS=$(date +%Y%m%d-%H%M%S)

usage() { echo "usage : $0 --simuler | --appliquer | --retour DOSSIER" >&2; exit 2; }
die()   { printf 'ERREUR : %s\n' "$*" >&2; exit 1; }
sec()   { grep -m1 "^$1=" "$SECRETS/$2" 2>/dev/null | cut -d= -f2- || true; }   # à rediriger, jamais afficher

MODE=${1:-}; RET=${2:-}
case $MODE in
  --simuler|--appliquer) [[ $# == 1 ]] || usage ;;
  --retour) [[ $# == 2 && -d $RET && $(realpath "$RET") == "$SAUV_RACINE"/captures-noires-* ]] || usage ;;
  *) usage ;;
esac

TMP=$(mktemp -d "/dev/shm/kodi-noires.XXXXXX" 2>/dev/null || mktemp -d)
VERROU_PRIS=0
nettoyer() {
  local rc=$?
  [[ $VERROU_PRIS == 1 ]] && rm -f "$VERROU"
  [[ -n ${SSHOPT+x} ]] && ssh "${SSHOPT[@]}" -O exit "root@$H" >/dev/null 2>&1 || true
  rm -rf "$TMP"; exit $rc
}
trap nettoyer EXIT

for t in python3 ssh sha256sum; do command -v "$t" >/dev/null || die "outil manquant : $t"; done
for k in COREELEC_HOST COREELEC_PASSWORD; do [[ -n $(sec "$k" media.env) ]] || die "secret manquant : $k (media.env)"; done
for k in KODI_WEB_USER KODI_WEB_PASSWORD; do [[ -n $(sec "$k" apps.env) ]] || die "secret manquant : $k (apps.env)"; done
H=$(sec COREELEC_HOST media.env)

sec COREELEC_PASSWORD media.env | tr -d '\n' > "$TMP/pw"; chmod 600 "$TMP/pw"
if command -v sshpass >/dev/null; then AUTH=(sshpass -f "$TMP/pw")
else printf "#!/bin/sh\ncat '%s'\n" "$TMP/pw" > "$TMP/askpass"; chmod 700 "$TMP/askpass"
     AUTH=(env SSH_ASKPASS="$TMP/askpass" SSH_ASKPASS_REQUIRE=force); fi
mkdir -p "$PILE/config/kodi-ssh"; chmod 700 "$PILE/config/kodi-ssh"
SSHOPT=(-o ControlMaster=auto -o "ControlPath=$TMP/cm" -o ControlPersist=120 -o ConnectTimeout=8
        -o StrictHostKeyChecking=accept-new -o "UserKnownHostsFile=$PILE/config/kodi-ssh/known_hosts"
        -o PubkeyAuthentication=no -o PreferredAuthentications=password,keyboard-interactive
        -o NumberOfPasswordPrompts=1 -o LogLevel=ERROR)
rssh() { "${AUTH[@]}" ssh "${SSHOPT[@]}" "root@$H" "$1"; }

# Player.GetActivePlayers par HTTP (port 8080) : 0 = aucune lecture ; identifiants lus dans apps.env, jamais affichés
hors_lecture() {
  python3 -I - "$H" <<'PY'
import json, sys, base64, urllib.request
e = {}
for l in open('/srv/media-stack/secrets/apps.env'):
    if '=' in l and not l.startswith('#'):
        k, v = l.strip().split('=', 1); e[k] = v
jeton = base64.b64encode((e['KODI_WEB_USER'] + ':' + e['KODI_WEB_PASSWORD']).encode()).decode()
r = urllib.request.Request('http://%s:8080/jsonrpc' % sys.argv[1],
    data=json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'Player.GetActivePlayers'}).encode(),
    headers={'Content-Type': 'application/json', 'Authorization': 'Basic ' + jeton})
res = json.load(urllib.request.urlopen(r, timeout=15)).get('result')
sys.exit(0 if res == [] else 1)
PY
}
garde_fous_ecriture() {
  [[ -e $VERROU ]] && { echo "KODI-VERROU présent : rien n'est écrit" >&2; exit 3; }
  hors_lecture || { echo "lecture en cours (ou Kodi injoignable) : rien n'est écrit" >&2; exit 3; }
  echo "captures-noires $TS $$" > "$VERROU"; VERROU_PRIS=1
}
liberer() { rm -f "$VERROU"; VERROU_PRIS=0; }

echo "== Contrôle de la cible ($H)"
[[ $(rssh hostname </dev/null) == CoreELEC ]] || die "hostname inattendu : arrêt"
rssh 'cat /etc/os-release' </dev/null | grep -qi '^NAME=.*CoreELEC' || die "l'hôte n'est pas une CoreELEC : arrêt"
echo "  CoreELEC confirmé"

if [[ $MODE == --retour ]]; then
  ( cd "$RET" && sha256sum -c --quiet SHA256SUMS ) || die "sauvegarde altérée : $RET"
  garde_fous_ecriture
  for f in "$RET"/*.png; do
    b=$(basename "$f")
    rssh "[ -e '$DOSSIER_BOX/$b' ] && echo existe || cat > '$DOSSIER_BOX/$b'" < "$f" | grep -q existe \
      && echo "  déjà présent, laissé tel quel : $b" || echo "  remis : $b"
  done
  liberer; echo "retour arrière terminé ($RET)"; exit 0
fi

# ------------------------------------------------------------------ candidats (lecture seule)
FILTRE=$(for t in $TAILLES_NOIRES; do printf ' -o -size %sc' "$t"; done); FILTRE=${FILTRE# -o }
rssh "cd $DOSSIER_BOX && find . -maxdepth 1 -type f -name '*.png' \\( $FILTRE \\) | sed 's|^\\./||' | sort" </dev/null > "$TMP/candidats"
mkdir -p "$TMP/copies"
: > "$TMP/retenus"
while read -r b; do
  [[ $b =~ ^[A-Za-z0-9._-]+\.png$ ]] || { echo "  nom ignoré : $b"; continue; }
  rssh "cat '$DOSSIER_BOX/$b'" </dev/null > "$TMP/copies/$b"
  if python3 -I "$OUTILS" noir "$TMP/copies/$b" | sed "s|$TMP/copies/||;s|^|  |"; then echo "$b" >> "$TMP/retenus"
  else rm -f "$TMP/copies/$b"; fi
done < "$TMP/candidats"
NB=$(wc -l < "$TMP/retenus")
echo "== $(wc -l < "$TMP/candidats") candidat(s) par la taille, $NB retenu(s) car entièrement noir(s)"

if [[ $MODE == --simuler || $NB == 0 ]]; then
  [[ $MODE == --simuler ]] && echo "simulation : rien n'est écrit (ni sur la box, ni dans les sauvegardes)"
  exit 0
fi

# ------------------------------------------------------------------ --appliquer
S=$SAUV_RACINE/captures-noires-$TS; mkdir -p "$S"; chmod 700 "$S"
while read -r b; do cp -p "$TMP/copies/$b" "$S/"; done < "$TMP/retenus"
( cd "$S" && sha256sum -- *.png > SHA256SUMS )
echo "copie datée sur la station : $S"
garde_fous_ecriture
while read -r b; do
  attendu=$(grep " $b\$" "$S/SHA256SUMS" | cut -d' ' -f1)
  rssh "s=\$(sha256sum '$DOSSIER_BOX/$b' | cut -d' ' -f1); [ \"\$s\" = '$attendu' ] && rm -f '$DOSSIER_BOX/$b' && echo ok" </dev/null | grep -q ok \
    && echo "  supprimé : $b" || echo "  laissé (contenu changé depuis la copie) : $b"
done < "$TMP/retenus"
liberer
echo "retour arrière : $0 --retour $S"
